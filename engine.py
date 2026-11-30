"""Browser execution for the examiner and the independent reviewer (Playwright engine).

Each role launches its own browser (separate process, profile and storage), replays the reviewed scenario through
the PolicyGate, and records only what it observed. Neither sees the other's observations or any verdict.
"""
import hashlib, os, time
from core import FIELDS, SCENARIOS, PolicyGate

# A2-003: keep Chromium from calling home while it tests a local fixture.
CHROMIUM_ARGS = ['--disable-background-networking', '--disable-component-update', '--disable-sync',
                 '--disable-default-apps', '--disable-domain-reliability', '--disable-client-side-phishing-detection',
                 '--no-first-run', '--no-default-browser-check', '--lang=ar', '--disable-translate',
                 '--disable-features=OptimizationHints,MediaRouter,Translate,AutofillServerCommunication,'
                 'CertificateTransparencyComponentUpdater']
STEP_TIMEOUT_MS = 3500
BROWSER_ENV = {'LANGUAGE': 'ar'}  # Chrome on Linux takes its UI language from LANGUAGE: Arabic UI, no translate prompt


def headed(role):
    """Settings «إظهار نافذة الفاحص» (or RAQEEB_HEADED=1): show the examiner's browser; the reviewer stays hidden."""
    from settings import effective
    return role == 'examiner' and effective()['show_examiner_window']


def _launch(pw, role='examiner'):
    return pw.chromium.launch(executable_path=os.environ.get('RAQEEB_CHROMIUM') or None, args=CHROMIUM_ARGS,
                              headless=not headed(role), env={**os.environ, **BROWSER_ENV})


def _session(pw, origin, mode, role='examiner'):
    browser = _launch(pw, role)
    ctx = browser.new_context(locale='ar-SA', viewport={'width': 1080, 'height': 670})
    entry = origin + SCENARIOS['entry'] + '?mode=' + mode
    allowed = {entry, origin + '/fixture.js', origin + '/style.css'}
    ctx.route('**/*', lambda r: r.continue_() if r.request.url in allowed else r.abort())
    page = ctx.new_page()
    page.set_default_timeout(STEP_TIMEOUT_MS)
    page.goto(entry, wait_until='domcontentloaded')
    return browser, page


def _do(page):
    def run(step):
        if step['action'] == 'fill':
            page.get_by_label(step['label'], exact=True).fill(step['value'])
        elif step['action'] == 'click':
            page.get_by_role(step['role'], name=step['name'], exact=True).click()
        elif step['action'] == 'reload':
            page.reload(wait_until='domcontentloaded')
    return run


def _observe(page, fields, timeout_error):
    seen = {}
    for f in fields:
        spec = FIELDS[f]
        try:
            loc = page.locator(spec['selector'])
            seen[f] = loc.all_inner_texts() if spec['kind'] == 'texts' else loc.inner_text()
        except timeout_error:
            seen[f] = None
    return seen


def run_role(pw, role, origin, mode, gate, emit, folder=None, frame=None):
    """Replay every case as `role`. The examiner also captures one screenshot per case into `folder`."""
    from playwright.sync_api import TimeoutError as BrowserTimeout
    browser, page = _session(pw, origin, mode, role)
    out = {}
    try:
        for case in SCENARIOS['cases']:
            cid = case['id']
            emit(role, 'بدء: ' + case['label'], case=cid)
            for step in case['steps']:
                gate.run(role, cid, step, _do(page))
                if frame:  # live view: the latest picture of this role's browser after each action
                    frame(role, page.screenshot(type='jpeg', quality=60), step['action'], cid)
            out[cid] = {'obs': _observe(page, case['fields'], BrowserTimeout)}
            if folder is not None:
                img = folder / (cid + '.png')
                page.screenshot(path=img)
                out[cid]['sha256'] = hashlib.sha256(img.read_bytes()).hexdigest()
            emit(role, 'سُجّلت الملاحظة: ' + case['label'], case=cid,
                 evidence=(cid + '.png') if folder is not None else None)
            time.sleep(0.15)
    finally:
        browser.close()
    return out


def engine_name():
    from settings import ENGINES, ConfigError, effective
    name = effective()['engine']
    if name not in ENGINES:
        raise ConfigError('محرك الفاحص غير معروف: ' + name)
    return name


def execute(origin, mode, folder, emit, ledger, frame=None):
    from playwright.sync_api import sync_playwright
    gate = PolicyGate(ledger)
    if engine_name() == 'browser-use':  # ADR-001: the model proposes; gate, reviewer and verdict stay deterministic
        import asyncio
        try:
            from bu_engine import run_examiner
        except ImportError:
            from settings import ConfigError
            raise ConfigError('محرك browser-use غير مثبت: pip install -r requirements-bu.txt (Python 3.11+)') from None
        emit('examiner', 'فتح منصة المشاريع الاصطناعية؛ الفاحص نموذج عبر browser-use')
        ex = asyncio.run(run_examiner(origin, mode, folder, emit, gate, frame))
        with sync_playwright() as pw:
            emit('reviewer', 'إعادة تنفيذ مستقلة حتمية في متصفح منفصل')
            rv = run_role(pw, 'reviewer', origin, mode, gate, emit, frame=frame)
        return _merge(ex, rv)
    with sync_playwright() as pw:
        emit('examiner', 'فتح منصة المشاريع الاصطناعية في متصفح الفاحص')
        ex = run_role(pw, 'examiner', origin, mode, gate, emit, folder, frame)
        emit('reviewer', 'إعادة تنفيذ مستقلة في متصفح منفصل')
        rv = run_role(pw, 'reviewer', origin, mode, gate, emit, frame=frame)
    return _merge(ex, rv)


def _merge(ex, rv):
    return [{'id': c['id'], 'label': c['label'], 'examiner': ex[c['id']]['obs'], 'reviewer': rv[c['id']]['obs'],
             'evidence': c['id'] + '.png', 'sha256': ex[c['id']]['sha256']} for c in SCENARIOS['cases']]
