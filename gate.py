"""Policy gate (ADR-001, ADR-003): every action a mode proposes is checked here before it runs.

The proposer may be a reviewed scenario file, a platform file or a model (browser-use); all pass through the same
check and the same ledger. Denials are logged, never run.
"""
import re, time

from verdict import now

# ---------------------------------------------------------------- policy gate (ADR-001, X-003)
class PolicyGate:
    """Every browser action is a proposal checked here before it runs. Today the proposer is the reviewed
    scenario file; a model proposer (browser-use) must pass through the same gate. Denials are logged, never run."""
    ALLOWED = {'fill': {'action', 'label', 'value'}, 'click': {'action', 'role', 'name'}, 'reload': {'action'},
               'open': {'action', 'url'}, 'inspect': {'action'},  # the read-only link audit (0.8)
               'goto': {'action', 'path'}, 'login': {'action', 'user', 'password'},  # platform audit (0.9)
               'rpc': {'action', 'model', 'method'}}  # BURHAN's independent read channel (0.10)
    ROLES = {'button'}
    RPC_READ = {'search_count', 'search_read'}  # read-only by construction: no write, create, unlink or call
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
        if step['action'] in ('open', 'inspect', 'goto', 'login', 'rpc') and not self.origin:
            return 'الإجراء متاح في تدقيق الروابط والمنصات فقط'
        if step['action'] == 'goto' and (not step['path'].startswith('/') or step['path'].startswith('//')):
            return 'مسار خارج المنصة المستهدفة'
        if step['action'] == 'login' and step['password'] != '••••':
            return 'كلمة المرور لا تُسجَّل'
        if step['action'] == 'rpc' and (step['method'] not in self.RPC_READ or not re.fullmatch(r'[a-z][a-z0-9_.]{0,63}', step['model'])):
            return 'استدعاء RPC غير مسموح: القراءة فقط'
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
