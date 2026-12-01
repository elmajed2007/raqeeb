"""Platform audit (0.9): Raqeeb signs in to a platform, enters data and checks what the platform did with it.

A platform file (platforms/*.json, or the user's own in ~/.config/raqeeb/platforms/) gives the origin, the login page
and the cases. Each case has `steps` (what BASEER does: goto, fill, click — data entry), `verify` (read-only pages)
and `observe` (what to read there and the reference value: text, count, or a sum check between rows and a total).

- BASEER (browser A) signs in, performs every case's steps, then reads the verify pages.
- BURHAN (browser B) signs in with the same account in a separate browser and only reads the verify pages: he never
  repeats the data entry, he checks its effect independently.
- With a `reviewer` block (0.10, ADR-004) BURHAN reads the listed fields through the platform's API instead
  (Odoo XML-RPC, read-only): what was stored, not what the page shows. Other fields he still reads in browser B.
- Writing is allowed only for this run, after the user confirmed it (ADR-003); the gate refuses fill/click otherwise.
- The password is typed into the login form and nowhere else: the ledger shows "••••".
"""
import hashlib, json, os, re, time
from pathlib import Path
from urllib.parse import urlsplit

from browsers import launch
from gate import PolicyGate
from verdict import SHA256, case_result, case_status, evidence_ok, field_status, normalize_number, same
from settings import ConfigError, config_dir, site_login

ROOT = Path(__file__).resolve().parent
KINDS = {'text', 'count', 'sum_check'}
STEP_KEYS = {'goto': {'action', 'path'}, 'fill': {'action', 'label', 'value'}, 'click': {'action', 'role', 'name'}}


def platform_dirs():
    return [ROOT / 'platforms', config_dir() / 'platforms']


def lab_origin():
    return os.environ.get('RAQEEB_LAB_ORIGIN') or None  # set by run.py when it serves the built-in test platform


def _check(p, pid):
    if not isinstance(p, dict) or not isinstance(p.get('name'), str) or not isinstance(p.get('cases'), list) or not p['cases']:
        raise ValueError(f'{pid}: الملف يحتاج name و cases')
    if not re.fullmatch(r'https?://[A-Za-z0-9.-]+(:\d{1,5})?', p.get('origin', '')):
        raise ValueError(f'{pid}: origin غير صالح')
    if not str(p.get('login', {}).get('path', '')).startswith('/'):
        raise ValueError(f'{pid}: login.path يجب أن يبدأ بـ /')
    ids = set()
    for c in p['cases']:
        if not re.fullmatch(r'[a-z][a-z0-9_]{0,40}', str(c.get('id', ''))) or c['id'] in ids:
            raise ValueError(f'{pid}: معرّف حالة غير صالح أو مكرر')
        ids.add(c['id'])
        for s in c.get('steps', []) + c.get('verify', []):
            if s.get('action') not in STEP_KEYS or set(s) != STEP_KEYS[s['action']]:
                raise ValueError(f"{pid}/{c['id']}: خطوة غير معروفة {s}")
        if any(s['action'] != 'goto' for s in c.get('verify', [])) or not c.get('verify'):
            raise ValueError(f"{pid}/{c['id']}: verify قراءة فقط (goto)")
        fields = set()
        for o in c.get('observe', []):
            if o.get('kind') not in KINDS or not o.get('field') or o['field'] in fields or 'expected' not in o:
                raise ValueError(f"{pid}/{c['id']}: observe غير صالح")
            fields.add(o['field'])
        if not fields:
            raise ValueError(f"{pid}/{c['id']}: لا شيء يُرصد")
    rv = p.get('reviewer')
    if rv is not None:
        from odoo_rpc import Channel, check_spec
        if not isinstance(rv, dict) or rv.get('channel') != Channel.name or set(rv) - {'channel', 'db', 'reads'}:
            raise ValueError(f'{pid}: reviewer يقبل channel = "{Channel.name}" مع db و reads')
        if not isinstance(rv.get('db'), str) or not rv['db'] or not isinstance(rv.get('reads'), dict):
            raise ValueError(f'{pid}: reviewer يحتاج db و reads')
        observed = {c['id']: {o['field'] for o in c['observe']} for c in p['cases']}
        for cid, reads in rv['reads'].items():
            if cid not in observed or not isinstance(reads, dict) or set(reads) - observed[cid]:
                raise ValueError(f'{pid}: reviewer.reads/{cid} لا يطابق حالات الملف وحقولها')
            for field, spec in reads.items():
                check_spec(spec, f'{pid}/{cid}/{field}')
    return p


def platforms():
    """{id: platform} from the shipped and the user's folders; the built-in lab only when its server runs."""
    out = {}
    for d in platform_dirs():
        for f in sorted(d.glob('*.json')) if d.is_dir() else []:
            p = json.loads(f.read_text(encoding='utf-8'))
            if p.get('origin') == '{lab}':
                if not lab_origin():
                    continue
                p['origin'] = lab_origin()
            out[f.stem] = _check(p, f.stem)
    return out


def writes(p):
    return any(s['action'] != 'goto' for c in p['cases'] for s in c.get('steps', []))


def channel_of(p, cid, field):
    rv = p.get('reviewer')
    return rv['channel'] if rv and field in rv['reads'].get(cid, {}) else 'ui'


def public(pid, p):
    return {'id': pid, 'name': p['name'], 'origin': p['origin'], 'writes': writes(p), 'cases': len(p['cases']),
            'reviewer_channel': p['reviewer']['channel'] if p.get('reviewer') else 'ui'}


def plan(p):
    return [{'id': c['id'], 'label': c['label'], 'fields': [o['field'] for o in c['observe']]} for c in p['cases']]


def _sub(value, run):
    return value.replace('{run}', run)


def _login(page, origin, path, user, password, gate, role):
    def act(step):
        page.goto(origin + path, wait_until='load')
        pw = page.locator('input[type=password]:visible').first
        form_user = page.locator('input:visible:not([type=password]):not([type=hidden]):not([type=submit])'
                                 ':not([type=checkbox]):not([type=radio]):not([type=button])').first
        form_user.fill(user)
        pw.fill(password)
        pw.press('Enter')
        page.wait_for_load_state('load')
        try:
            page.wait_for_load_state('networkidle', timeout=5000)
        except Exception:
            pass
        if page.locator('input[type=password]:visible').count():
            raise ConfigError(f'تعذّر الدخول إلى {origin} بالحساب «{user}»: ما زالت صفحة الدخول ظاهرة. راجع بيانات الدخول في الإعدادات')
    gate.run(role, 'signin', {'action': 'login', 'user': user, 'password': '••••'}, act)


def _do(page, origin, run):
    def act(step):
        a = step['action']
        if a == 'goto':
            page.goto(origin + _sub(step['path'], run), wait_until='load')
        elif a == 'fill':
            page.get_by_label(step['label'], exact=True).fill(_sub(step['value'], run))
        elif a == 'click':
            page.get_by_role(step['role'], name=step['name'], exact=True).click()
            page.wait_for_load_state('load')
    return act


def _observe(page, observe, run=''):
    seen = {}
    for o in observe:
        try:
            if o['kind'] == 'count':
                seen[o['field']] = str(page.locator(_sub(o['selector'], run)).count())
            elif o['kind'] == 'text':
                loc = page.locator(_sub(o['selector'], run))
                seen[o['field']] = loc.first.inner_text(timeout=2000).strip() if loc.count() else None
            else:  # sum_check: data analysis — do the rows add up to the total the platform shows?
                rows = [normalize_number(t) or t for t in page.locator(o['rows']).all_inner_texts()]
                total = page.locator(o['total']).first.inner_text(timeout=2000).strip()
                nums = [int(r) for r in rows if str(r).lstrip('-').isdigit()]
                t = normalize_number(total)
                seen[o['field']] = ('متطابق' if t is not None and len(nums) == len(rows) and sum(nums) == int(t)
                                    else f'الصفوف {sum(nums)} والإجمالي {total}')
        except Exception:
            seen[o['field']] = None
    return seen


def _role(pw, role, p, user, password, gate, emit, run, folder=None, frame=None, write=False):
    origin = p['origin']
    browser = launch(pw, role)
    try:
        ctx = browser.new_context(locale='ar-SA', viewport={'width': 1280, 'height': 800})
        ctx.route('**/*', lambda r: r.abort() if (r.request.is_navigation_request() and r.request.frame.parent_frame is None
                                                    and f'{urlsplit(r.request.url).scheme}://{urlsplit(r.request.url).netloc}' != origin
                                                    and r.request.url != 'about:blank') else r.continue_())
        page = ctx.new_page()
        page.set_default_timeout(15000)
        name = 'بصير' if role == 'examiner' else 'برهان'
        emit(role, f'{name} يسجّل الدخول إلى {origin} في متصفح {"A" if role == "examiner" else "B"}', case='signin')
        _login(page, origin, p['login']['path'], user, password, gate, role)
        if frame:
            frame(role, page.screenshot(type='jpeg', quality=60), 'open', 'signin')
        act = _do(page, origin, run)
        out = {}
        if write:  # BASEER enters every case's data first
            for c in p['cases']:
                if c.get('steps'):
                    emit(role, 'إدخال: ' + c['label'], case=c['id'])
                for s in c.get('steps', []):
                    gate.run(role, c['id'], dict(s), act)
                    if frame:
                        frame(role, page.screenshot(type='jpeg', quality=60), s['action'], c['id'])
        for c in p['cases']:  # then both read the effect on the verify pages
            ui = [o for o in c['observe'] if role == 'examiner' or channel_of(p, c['id'], o['field']) == 'ui']
            if not ui:
                continue  # BURHAN reads every field of this case through the platform's API
            for s in c['verify']:
                gate.run(role, c['id'], dict(s), act)
            if frame:
                frame(role, page.screenshot(type='jpeg', quality=60), 'goto', c['id'])
            out[c['id']] = {'obs': _observe(page, ui, run)}
            if folder is not None:
                img = folder / (c['id'] + '.png')
                page.screenshot(path=img, full_page=True)
                out[c['id']]['sha256'] = hashlib.sha256(img.read_bytes()).hexdigest()
            emit(role, 'سُجّلت الملاحظة: ' + c['label'], case=c['id'],
                 evidence=(c['id'] + '.png') if folder is not None else None)
            time.sleep(0.1)
        return out
    finally:
        browser.close()


def _rpc_reads(p, user, password, gate, emit, run):
    from odoo_rpc import Channel
    rv = p['reviewer']
    ch = Channel(p['origin'], rv['db'], user, password, gate)
    emit('reviewer', f'برهان يقرأ البيانات المخزّنة عبر واجهة RPC للقراءة فقط (قاعدة {rv["db"]})', case='signin')
    try:
        ch.login()
        out = {}
        for c in p['cases']:
            reads = rv['reads'].get(c['id'], {})
            out[c['id']] = {f: ch.read(c['id'], spec, run) for f, spec in reads.items()}
            if reads:
                emit('reviewer', 'قُرئت البيانات المخزّنة: ' + c['label'], case=c['id'])
        return out
    finally:
        ch.close()


def execute_platform(pid, p, run, folder, emit, ledger, frame=None, confirmed=False, secrets=None):
    from playwright.sync_api import sync_playwright
    w = writes(p)
    if w and not confirmed:
        raise ConfigError('هذه المنصة يُدخل فيها رقيب بيانات؛ أكّد الكتابة قبل التشغيل')
    user, password = site_login(p['origin'])
    if secrets is not None:
        secrets.append(password)  # redacted from any error text that reaches the disk or the screen
    examiner_gate = PolicyGate(ledger, origin=p['origin'], write=w)
    reviewer_gate = PolicyGate(ledger, origin=p['origin'], write=False)  # BURHAN only reads
    needs_browser_b = any(channel_of(p, c['id'], o['field']) == 'ui' for c in p['cases'] for o in c['observe'])
    with sync_playwright() as pw:
        ex = _role(pw, 'examiner', p, user, password, examiner_gate, emit, run, folder, frame, write=w)
        rpc = _rpc_reads(p, user, password, reviewer_gate, emit, run) if p.get('reviewer') else {}
        rv = {}
        if needs_browser_b:
            emit('reviewer', 'برهان يتحقق من الأثر مستقلًّا في متصفح B دون أن يكرر الإدخال')
            rv = _role(pw, 'reviewer', p, user, password, reviewer_gate, emit, run, frame=frame)
    password = None
    out = []
    for c in p['cases']:
        seen = {**rv.get(c['id'], {}).get('obs', {}), **rpc.get(c['id'], {})}
        out.append({'id': c['id'], 'label': c['label'], 'examiner': ex[c['id']]['obs'],
                    'reviewer': {o['field']: seen.get(o['field']) for o in c['observe']},
                    'expected': {o['field']: str(o['expected']) for o in c['observe']},
                    'names': {o['field']: o.get('name', o['field']) for o in c['observe']},
                    'channels': {o['field']: channel_of(p, c['id'], o['field']) for o in c['observe']},
                    'evidence': c['id'] + '.png', 'sha256': ex[c['id']]['sha256']})
    return out


# ---------------------------------------------------------------- report schema and judge
CASE_KEYS = {'id', 'label', 'examiner', 'reviewer', 'expected', 'names', 'evidence', 'sha256'}
CHANNELS = {'ui', 'odoo-rpc'}


def validate(cases):
    if not isinstance(cases, list) or not cases:
        raise ValueError('platform cases are missing')
    seen = set()
    for c in cases:
        # 0.9 reports have no `channels` (every reading was a page); 0.10 reports name each field's channel
        if not isinstance(c, dict) or set(c) not in (CASE_KEYS, CASE_KEYS | {'channels'}):
            raise ValueError('platform case: unexpected fields')
        if c['id'] in seen or not re.fullmatch(r'[a-z][a-z0-9_]{0,40}', str(c['id'])) or c['evidence'] != c['id'] + '.png':
            raise ValueError(f"platform case {c.get('id')}: bad id or evidence")
        seen.add(c['id'])
        if not isinstance(c['sha256'], str) or not SHA256.fullmatch(c['sha256']):
            raise ValueError(f"case {c['id']}: sha256 must be 64 hex characters")
        fields = set(c['expected'])
        if not fields or set(c['names']) != fields or any(not isinstance(c[s], dict) or set(c[s]) != fields
                                                          for s in ('examiner', 'reviewer')):
            raise ValueError(f"case {c['id']}: observations must cover {sorted(fields)}")
        if 'channels' in c and (not isinstance(c['channels'], dict) or set(c['channels']) != fields
                                or set(c['channels'].values()) - CHANNELS):
            raise ValueError(f"case {c['id']}: channels must name a known channel for every field")


def judge(cases, folder):
    """verdict.field_status per field; a field BURHAN read through the platform's API counts as an independent channel."""
    out = []
    for c in cases:
        rows, statuses = [], []
        for f, exp in c['expected'].items():
            ex, rv = c['examiner'][f], c['reviewer'][f]
            channel = c.get('channels', {}).get(f, 'ui')
            st = field_status(ex is not None and rv is not None, same(ex, rv), same(ex, exp), same(rv, exp),
                              independent=channel != 'ui')
            statuses.append(st)
            rows.append({'field': f, 'name': c['names'][f], 'expected': exp, 'examiner': ex, 'reviewer': rv,
                         'channel': channel, 'status': st})
        valid = evidence_ok(folder, c)
        out.append(case_result(c, case_status(statuses, valid), valid, rows))
    return out
