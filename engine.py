"""Browser execution for the examiner and the independent reviewer (Playwright engine).

Each role launches its own browser (separate process, profile and storage), replays the reviewed scenario through
the PolicyGate, and records only what it observed. Neither sees the other's observations or any verdict.
"""
import hashlib, os, time
from core import FIELDS, SCENARIOS, PolicyGate

# A2-003: keep Chromium from calling home while it tests a local fixture.
CHROMIUM_ARGS = ['--disable-background-networking', '--disable-component-update', '--disable-sync',
                 '--disable-default-apps', '--disable-domain-reliability', '--disable-client-side-phishing-detection',
                 '--no-first-run', '--no-default-browser-check',
                 '--disable-features=OptimizationHints,MediaRouter,Translate,AutofillServerCommunication,'
                 'CertificateTransparencyComponentUpdater']
STEP_TIMEOUT_MS = 3500


def _launch(pw):
    return pw.chromium.launch(executable_path=os.environ.get('RAQEEB_CHROMIUM') or None, args=CHROMIUM_ARGS)


def _session(pw, origin, mode):
    browser = _launch(pw)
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


def run_role(pw, role, origin, mode, gate, emit, folder=None):
    """Replay every case as `role`. The examiner also captures one screenshot per case into `folder`."""
    from playwright.sync_api import TimeoutError as BrowserTimeout
    browser, page = _session(pw, origin, mode)
    out = {}
    try:
        for case in SCENARIOS['cases']:
            cid = case['id']
            emit(role, 'بدء: ' + case['label'], case=cid)
            for step in case['steps']:
                gate.run(role, cid, step, _do(page))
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
    name = os.environ.get('RAQEEB_ENGINE', 'playwright').strip()
    if name not in ('playwright', 'browser-use'):
        raise ValueError('RAQEEB_ENGINE must be playwright or browser-use')
    return name


def execute(origin, mode, folder, emit, ledger):
    from playwright.sync_api import sync_playwright
    gate = PolicyGate(ledger)
    if engine_name() == 'browser-use':  # ADR-001: the model proposes; gate, reviewer and verdict stay deterministic
        import asyncio
        from bu_engine import run_examiner
        emit('examiner', 'فتح منصة المشاريع الاصطناعية؛ الفاحص نموذج عبر browser-use')
        ex = asyncio.run(run_examiner(origin, mode, folder, emit, gate))
        with sync_playwright() as pw:
            emit('reviewer', 'إعادة تنفيذ مستقلة حتمية في متصفح منفصل')
            rv = run_role(pw, 'reviewer', origin, mode, gate, emit)
        return _merge(ex, rv)
    with sync_playwright() as pw:
        emit('examiner', 'فتح منصة المشاريع الاصطناعية في متصفح الفاحص')
        ex = run_role(pw, 'examiner', origin, mode, gate, emit, folder)
        emit('reviewer', 'إعادة تنفيذ مستقلة في متصفح منفصل')
        rv = run_role(pw, 'reviewer', origin, mode, gate, emit)
    return _merge(ex, rv)


def _merge(ex, rv):
    return [{'id': c['id'], 'label': c['label'], 'examiner': ex[c['id']]['obs'], 'reviewer': rv[c['id']]['obs'],
             'evidence': c['id'] + '.png', 'sha256': ex[c['id']]['sha256']} for c in SCENARIOS['cases']]
