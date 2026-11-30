"""Raqeeb core: scenario source, business-rule oracle, policy gate, verdict and signed reports.

No browser code lives here, so the examiner engine (Playwright today, browser-use later per ADR-001) and the
reviewer share one definition of what is expected and one way of judging it.
"""
import hashlib, hmac, json, os, re, time, unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCENARIOS = json.loads((ROOT / 'scenarios.json').read_text(encoding='utf-8'))
CASE_IDS = tuple(c['id'] for c in SCENARIOS['cases'])
FIELDS = SCENARIOS['observe']

# One glossary for every surface (report, UI, model review). Codes are stable; labels are what people read.
CASE_LABEL = {'pass': 'نجح', 'fail': 'فشل', 'review': 'يحتاج مراجعة'}
RUN_LABEL = {'pass': 'ناجح', 'fail': 'لا يطابق التوقعات', 'review': 'يحتاج مراجعة'}
MSG_NAME = 'اسم المشروع مطلوب'
MSG_VALUE = 'قيمة المشروع مطلوبة'
REPORT_MAX = 64_000


def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


# ---------------------------------------------------------------- normalization (A3-001)
_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')
_BIDI = dict.fromkeys(map(ord, '\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069'))
_INT = re.compile(r'-?(0|[1-9]\d*)')
_GROUPED = re.compile(r'-?[1-9]\d{0,2}(?:([,٬\u066c])\d{3})(?:\1\d{3})*')


def normalize_number(text):
    """Strict: '٣٦٠' / '۳۶۰' / '1,200' / '١٬٢٠٠' -> '360' / '1200'. Bidi marks around the number are ignored.
    Malformed renderings ('3 6 0', '36,0', '0360', superscripts, decimals) -> None, so they never pass."""
    if text is None:
        return None
    s = str(text).translate(_BIDI).strip().translate(_DIGITS)
    if _INT.fullmatch(s):
        return str(int(s))
    if _GROUPED.fullmatch(s):
        return str(int(re.sub(r'[,٬\u066c]', '', s)))
    return None


def normalize(field, raw):
    kind = FIELDS[field]['kind']
    if raw is None:
        return None
    if kind == 'number':  # a malformed rendering stays comparable (both sides saw it) but never equals a number
        n = normalize_number(raw)
        return n if n is not None else 'malformed:' + str(raw).strip()
    if kind == 'texts':
        return [unicodedata.normalize('NFKC', x).strip() for x in raw]
    return unicodedata.normalize('NFKC', raw).strip()


# ---------------------------------------------------------------- oracle (X-001, A1-005)
def oracle():
    """Expected observations per case, derived from the business rules and the scenario inputs alone.
    Rules (README): a project needs a non-empty name and a whole value >= 1; total = sum of accepted values;
    rows persist across a reload; a reload clears the message and the form."""
    rows, form, message, expected = [], {'اسم المشروع': '', 'قيمة المشروع': ''}, '', {}
    for case in SCENARIOS['cases']:
        for step in case['steps']:
            if step['action'] == 'fill':
                form[step['label']] = step['value']
            elif step['action'] == 'click':
                name, value = form['اسم المشروع'].strip(), form['قيمة المشروع'].strip()
                if not name:
                    message = MSG_NAME
                elif not re.fullmatch(r'\d+', value) or int(value) < 1:
                    message = MSG_VALUE
                else:
                    rows.append((name, int(value)))
                    message = ''
                    form = {k: '' for k in form}
            elif step['action'] == 'reload':
                message, form = '', {k: '' for k in form}
        state = {'names': [n for n, _ in rows], 'count': str(len(rows)),
                 'total': str(sum(v for _, v in rows)), 'validation': message}
        expected[case['id']] = {f: state[f] for f in case['fields']}
    return expected


# ---------------------------------------------------------------- policy gate (ADR-001, X-003)
class PolicyGate:
    """Every browser action is a proposal checked here before it runs. Today the proposer is the reviewed
    scenario file; a model proposer (browser-use) must pass through the same gate. Denials are logged, never run."""
    ALLOWED = {'fill': {'action', 'label', 'value'}, 'click': {'action', 'role', 'name'}, 'reload': {'action'},
               'open': {'action', 'url'}, 'inspect': {'action'},  # the read-only link audit (0.8)
               'goto': {'action', 'path'}, 'login': {'action', 'user', 'password'}}  # platform audit (0.9)
    ROLES = {'button'}
    WRITES = {'fill', 'click'}

    def __init__(self, ledger, origin=None, write=True):
        # origin=None: the built-in fixture (its own scenario file). With an origin, fill/click run only when this
        # run was confirmed for writing (ADR-003); the reviewer's gate never allows them.
        self.ledger, self.seq, self.origin, self.write = ledger, 0, origin, write

    def check(self, step):
        keys = self.ALLOWED.get(step.get('action'))
        if keys is None:
            return 'إجراء غير مسموح'
        if set(step) != keys:
            return 'حقول الإجراء لا تطابق السياسة'
        if any(not isinstance(step[k], str) or len(step[k]) > 200 for k in keys):
            return 'قيمة غير صالحة'
        if step['action'] == 'click' and step['role'] not in self.ROLES:
            return 'دور عنصر غير مسموح'
        if step['action'] == 'open' and not (self.origin and (step['url'] == self.origin or step['url'].startswith(self.origin + '/'))):
            return 'فتح عنوان خارج المنصة المستهدفة'
        if step['action'] in ('open', 'inspect', 'goto', 'login') and not self.origin:
            return 'الإجراء متاح في تدقيق الروابط والمنصات فقط'
        if step['action'] == 'goto' and (not step['path'].startswith('/') or step['path'].startswith('//')):
            return 'مسار خارج المنصة المستهدفة'
        if step['action'] == 'login' and step['password'] != '••••':
            return 'كلمة المرور لا تُسجَّل'
        if step['action'] in self.WRITES and self.origin and not self.write:
            return 'الكتابة غير مسموحة في هذا التشغيل'
        return None

    # ADR-001 L2 for model-written Python cells (browser-use). Defense in depth, not a sandbox: Python can reach the
    # browser in ways no text check sees, so L1 (allowed_domains + route allowlist) and L3 (deterministic verdict) stay.
    CELL_DENY = [
        (re.compile(r'\b(import|from)\s+(os|sys|subprocess|socket|shutil|pathlib|urllib|requests|http|ctypes|importlib)\b'),
         'استيراد وحدة نظام أو شبكة غير مسموح'),
        (re.compile(r'\b(open|exec|eval|compile|__import__|http_get|upload_file)\s*\('), 'دالة نظام أو شبكة غير مسموحة'),
        (re.compile(r'\b(file|chrome|devtools|javascript):', re.I), 'مخطط عنوان غير مسموح'),
        (re.compile(r"""['"](Fetch|Network|Target|Browser|Storage|Page\.navigate)\b"""), 'أمر CDP غير مسموح'),
    ]

    def check_cell(self, code, origin):
        if not isinstance(code, str) or len(code) > 8000:
            return 'خلية غير صالحة'
        for url in re.findall(r'https?://[^\s\'"()<>]+', code):
            if not (url == origin or url.startswith(origin + '/')):
                return 'عنوان خارج بيئة الاختبار: ' + url[:80]
        for pattern, reason in self.CELL_DENY:
            if pattern.search(code):
                return reason
        return None

    def cell(self, actor, case_id, code, origin):
        """Gate one model-written cell. Returns the denial reason (the cell must not run) or None."""
        self.seq += 1
        reason = self.check_cell(code, origin)
        self.ledger.append({'act': f'ACT-{actor[0].upper()}{self.seq:04d}', 'actor': actor, 'case': case_id,
                            'step': {'action': 'python', 'code': str(code)[:600]}, 'at': now(),
                            'decision': 'deny' if reason else 'allow', **({'reason': reason} if reason else {})})
        return reason

    def deny(self, actor, case_id, step, reason):
        """Record a step the policy refused after the fact (e.g. a redirect that left the target platform)."""
        self.seq += 1
        self.ledger.append({'act': f'ACT-{actor[0].upper()}{self.seq:04d}', 'actor': actor, 'case': case_id,
                            'step': dict(step), 'at': now(), 'decision': 'deny', 'reason': reason})

    def run(self, actor, case_id, step, execute):
        self.seq += 1
        entry = {'act': f'ACT-{actor[0].upper()}{self.seq:04d}', 'actor': actor, 'case': case_id,
                 'step': dict(step), 'at': now()}
        reason = self.check(step)
        if reason:
            entry.update(decision='deny', reason=reason)
            self.ledger.append(entry)
            raise PermissionError(reason)
        t0 = time.monotonic()
        try:
            execute(step)
            entry['decision'] = 'allow'
        except Exception as e:
            entry.update(decision='allow', error=type(e).__name__)
            raise
        finally:
            entry['ms'] = round((time.monotonic() - t0) * 1000)
            if entry not in self.ledger:
                self.ledger.append(entry)


# ---------------------------------------------------------------- schema (A1-002, A1-003)
def validate_cases(cases):
    if not isinstance(cases, list) or [c.get('id') if isinstance(c, dict) else None for c in cases] != list(CASE_IDS):
        raise ValueError('report cases are missing, duplicated or out of order')
    for c in cases:
        cid = c['id']
        need = {'id', 'label', 'examiner', 'reviewer', 'evidence', 'sha256'}
        if set(c) != need:
            raise ValueError(f'case {cid}: fields must be exactly {sorted(need)}')
        if c['evidence'] != cid + '.png':
            raise ValueError(f'case {cid}: evidence must be {cid}.png')
        if not isinstance(c['sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', c['sha256']):
            raise ValueError(f'case {cid}: sha256 must be 64 hex characters')
        fields = next(x['fields'] for x in SCENARIOS['cases'] if x['id'] == cid)
        for side in ('examiner', 'reviewer'):
            if not isinstance(c[side], dict) or set(c[side]) != set(fields):
                raise ValueError(f'case {cid}: {side} observations must cover {fields}')


# ---------------------------------------------------------------- verdict (A5-001)
def judge(cases, folder):
    """Per case: unverifiable evidence, a missing observation or examiner/reviewer disagreement -> review;
    both agree and match the oracle -> pass; both agree and differ from it -> fail."""
    expected, out = oracle(), []
    for c in cases:
        img = folder / c['evidence']
        valid = img.is_file() and hashlib.sha256(img.read_bytes()).hexdigest() == c['sha256']
        rows, status = [], 'pass'
        for f in expected[c['id']]:
            ex, rv = normalize(f, c['examiner'][f]), normalize(f, c['reviewer'][f])
            exp = expected[c['id']][f]
            rows.append({'field': f, 'expected': exp, 'examiner': c['examiner'][f], 'reviewer': c['reviewer'][f]})
            if ex is None or rv is None or ex != rv:
                status = 'review'
            elif ex != exp and status == 'pass':
                status = 'fail'
        if not valid:
            status = 'review'
        out.append({'id': c['id'], 'status': status, 'label': CASE_LABEL[status], 'evidence_valid': valid,
                    'fields': rows, 'evidence': c['evidence']})
    return out


# ---------------------------------------------------------------- link audit (0.8): rule outcomes, not raw values
def validate_site_cases(cases):
    from site_audit import SITE_CASES, EVIDENCE
    if not isinstance(cases, list) or [c.get('id') if isinstance(c, dict) else None for c in cases] != [c['id'] for c in SITE_CASES]:
        raise ValueError('link audit cases are missing, duplicated or out of order')
    for c, spec in zip(cases, SITE_CASES, strict=True):
        if set(c) != {'id', 'label', 'examiner', 'reviewer', 'evidence', 'sha256'} or c['evidence'] != EVIDENCE:
            raise ValueError(f"case {c['id']}: unexpected fields")
        if not isinstance(c['sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', c['sha256']):
            raise ValueError(f"case {c['id']}: sha256 must be 64 hex characters")
        names = {f for f, _, _ in spec['fields']}
        for side in ('examiner', 'reviewer'):
            obs = c[side]
            if not isinstance(obs, dict) or set(obs) != names or any(
                    not isinstance(v, dict) or set(v) != {'value', 'ok'} or not isinstance(v['ok'], bool) for v in obs.values()):
                raise ValueError(f"case {c['id']}: {side} observations must cover {sorted(names)}")


def judge_site(cases, folder):
    """Per check: both browsers meet the rule -> pass; both break it -> fail (confirmed);
    they disagree, or the evidence does not verify -> review."""
    from site_audit import SITE_CASES
    out = []
    for c, spec in zip(cases, SITE_CASES, strict=True):
        img = folder / c['evidence']
        valid = img.is_file() and hashlib.sha256(img.read_bytes()).hexdigest() == c['sha256']
        rows, status = [], 'pass'
        for f, name, rule in spec['fields']:
            ex, rv = c['examiner'][f], c['reviewer'][f]
            rows.append({'field': f, 'name': name, 'expected': rule, 'examiner': ex['value'], 'reviewer': rv['value'],
                         'examiner_ok': ex['ok'], 'reviewer_ok': rv['ok']})
            if ex['ok'] != rv['ok']:
                status = 'review'
            elif not ex['ok'] and status == 'pass':
                status = 'fail'
        if not valid:
            status = 'review'
        out.append({'id': c['id'], 'status': status, 'label': CASE_LABEL[status], 'evidence_valid': valid,
                    'fields': rows, 'evidence': c['evidence']})
    return out


# ---------------------------------------------------------------- platform audit (0.9): data entered, effect checked
def validate_platform_cases(cases):
    if not isinstance(cases, list) or not cases:
        raise ValueError('platform cases are missing')
    seen = set()
    for c in cases:
        if not isinstance(c, dict) or set(c) != {'id', 'label', 'examiner', 'reviewer', 'expected', 'names', 'evidence', 'sha256'}:
            raise ValueError('platform case: unexpected fields')
        if c['id'] in seen or not re.fullmatch(r'[a-z][a-z0-9_]{0,40}', str(c['id'])) or c['evidence'] != c['id'] + '.png':
            raise ValueError(f"platform case {c.get('id')}: bad id or evidence")
        seen.add(c['id'])
        if not isinstance(c['sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', c['sha256']):
            raise ValueError(f"case {c['id']}: sha256 must be 64 hex characters")
        fields = set(c['expected'])
        if not fields or set(c['names']) != fields or any(not isinstance(c[s], dict) or set(c[s]) != fields
                                                          for s in ('examiner', 'reviewer')):
            raise ValueError(f"case {c['id']}: observations must cover {sorted(fields)}")


def _same(a, b):
    if a is None or b is None:
        return False
    na, nb = normalize_number(a), normalize_number(b)
    return (na == nb) if (na is not None and nb is not None) else unicodedata.normalize('NFC', str(a).strip()) == unicodedata.normalize('NFC', str(b).strip())


def judge_platform(cases, folder):
    """As judge(): a missing reading or BASEER/BURHAN disagreement -> review; both agree with the reference -> pass;
    both agree and differ from it -> fail (a confirmed defect). Numbers compare after digit normalization."""
    out = []
    for c in cases:
        img = folder / c['evidence']
        valid = img.is_file() and hashlib.sha256(img.read_bytes()).hexdigest() == c['sha256']
        rows, status = [], 'pass'
        for f, exp in c['expected'].items():
            ex, rv = c['examiner'][f], c['reviewer'][f]
            rows.append({'field': f, 'name': c['names'][f], 'expected': exp, 'examiner': ex, 'reviewer': rv})
            if ex is None or rv is None or not _same(ex, rv):
                status = 'review'
            elif not _same(ex, exp) and status == 'pass':
                status = 'fail'
        if not valid:
            status = 'review'
        out.append({'id': c['id'], 'status': status, 'label': CASE_LABEL[status], 'evidence_valid': valid,
                    'fields': rows, 'evidence': c['evidence']})
    return out


def overall(review):
    codes = {r['status'] for r in review}
    code = 'review' if 'review' in codes else 'fail' if 'fail' in codes else 'pass'
    return code, RUN_LABEL[code]


# ---------------------------------------------------------------- signing (A6-001)
def _key(reports_dir, create=True):
    env = os.environ.get('RAQEEB_HMAC_KEY', '').strip()
    if env:
        return bytes.fromhex(env)
    path = Path(reports_dir) / '.hmac_key'
    if not path.exists():
        if not create:  # verifying never mints a key: a report without its key cannot be verified
            raise IntegrityError('no signing key found for this report')
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as fh:
            fh.write(os.urandom(32).hex())
    return bytes.fromhex(path.read_text().strip())


def _canonical(body):
    return json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def sign(body, reports_dir):
    mac = hmac.new(_key(reports_dir), _canonical(body), hashlib.sha256).hexdigest()
    return {**body, 'integrity': {'alg': 'HMAC-SHA256', 'mac': mac}}


class IntegrityError(ValueError):
    pass


def load_verified(path):
    """Read a report, refuse it unless its HMAC verifies, then re-judge it from its own observations.
    Returns (report, re-judged review). The stored verdict is never trusted on its own."""
    path = Path(path)
    if path.stat().st_size > REPORT_MAX:
        raise ValueError('report exceeds size cap')
    doc = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(doc, dict) or not isinstance(doc.get('integrity'), dict):
        raise IntegrityError('report is not signed')
    body = {k: v for k, v in doc.items() if k != 'integrity'}
    good = hmac.new(_key(path.parent.parent, create=False), _canonical(body), hashlib.sha256).hexdigest()
    if doc['integrity'].get('alg') != 'HMAC-SHA256' or not hmac.compare_digest(good, str(doc['integrity'].get('mac'))):
        raise IntegrityError('report signature does not verify: it was changed after it was issued')
    if body.get('type') == 'platform':
        validate_platform_cases(body.get('cases'))
        return body, judge_platform(body['cases'], path.parent)
    if body.get('type') == 'site':
        validate_site_cases(body.get('cases'))
        return body, judge_site(body['cases'], path.parent)
    validate_cases(body.get('cases'))
    return body, judge(body['cases'], path.parent)
