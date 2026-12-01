"""Link audit (0.8): BASEER (browser A) and BURHAN (browser B) each open the same link independently and inspect it
read-only — no clicks, no typing, no form submission — so auditing a real app cannot change its data. Every check is
a rule with a yes/no outcome; the verdict compares the two outcomes (site_audit.judge), never raw timings or counts.

Cookies handed over by Raqeeb's own browser (the logged-in session) are used for this run only: they are added to
both browsers, never written to the report, the ledger, the events or the disk.
"""
import hashlib, ipaddress, time

from settings import ConfigError
from urllib.parse import urlsplit, urlunsplit

from browsers import launch
from gate import PolicyGate
from verdict import SHA256, case_result, case_status, evidence_ok, field_status

# A6-002: Raqeeb's own defaults, not a published standard (see docs/ADR-002). Near them the two browsers can
# disagree; that is reported as «يحتاج مراجعة», never as a defect.
DOM_READY_MS, LOAD_MS = 3000, 6000

# id, Arabic label, fields: (field id, Arabic name, rule shown as "expected")
SITE_CASES = [
    {'id': 'load', 'label': 'فتح الرابط دون خطأ', 'fields': [
        ('http_status', 'رمز استجابة الصفحة', 'أقل من 400'), ('same_origin', 'بقيت الصفحة على نفس المنصة', 'نعم')]},
    {'id': 'errors', 'label': 'لا أخطاء برمجية في الصفحة', 'fields': [
        ('console_errors', 'أخطاء وحدة التحكم', '0'), ('page_exceptions', 'استثناءات غير معالجة', '0')]},
    {'id': 'network', 'label': 'لا طلبات فاشلة', 'fields': [('failed_requests', 'طلبات فاشلة (4xx/5xx أو انقطاع)', '0')]},
    {'id': 'structure', 'label': 'بنية الصفحة', 'fields': [
        ('title', 'عنوان الصفحة', 'غير فارغ'), ('h1', 'عناوين h1', '1 على الأقل'), ('lang', 'لغة الصفحة (lang)', 'محدّدة')]},
    {'id': 'direction', 'label': 'الاتجاه مع النص العربي', 'fields': [('rtl', 'اتجاه الصفحة', 'من اليمين لليسار إن كان فيها عربي')]},
    {'id': 'a11y', 'label': 'إمكانية الوصول', 'fields': [
        ('images_no_alt', 'صور بلا نص بديل', '0'), ('unlabeled_fields', 'حقول بلا تسمية', '0'),
        ('unnamed_buttons', 'أزرار بلا اسم', '0')]},
    {'id': 'security', 'label': 'الأمان الأساسي', 'fields': [
        ('https', 'اتصال مشفّر HTTPS', 'نعم (إلا على الجهاز المحلي)'), ('mixed_content', 'محتوى غير مشفّر داخل صفحة مشفّرة', '0'),
        ('nosniff', 'ترويسة X-Content-Type-Options', 'موجودة'), ('frame_protection', 'حماية من التضمين (X-Frame-Options أو CSP)', 'موجودة')]},
    {'id': 'speed', 'label': 'سرعة التحميل', 'fields': [
        ('dom_ready_ms', 'جاهزية الصفحة (ملّي ثانية)', f'{DOM_READY_MS} أو أقل (حدّ رقيب الافتراضي)'),
        ('load_ms', 'اكتمال التحميل (ملّي ثانية)', f'{LOAD_MS} أو أقل (حدّ رقيب الافتراضي)')]},
]
SITE_IDS = tuple(c['id'] for c in SITE_CASES)
EVIDENCE = 'page.png'

DOM_PROBE = r"""() => {
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const named = e => (e.getAttribute('aria-label') || '').trim() || (e.getAttribute('aria-labelledby') || '').trim() || (e.getAttribute('title') || '').trim();
  const labelled = e => named(e) || (e.id && document.querySelector('label[for="' + CSS.escape(e.id) + '"]')) || e.closest('label');
  const fields = [...document.querySelectorAll('input,select,textarea')].filter(e => vis(e) && !['hidden','submit','button','reset','image'].includes((e.type || '').toLowerCase()));
  const buttons = [...document.querySelectorAll('button,[role=button],input[type=submit],input[type=button]')].filter(vis);
  const text = (document.body && document.body.innerText) || '';
  return {
    title: document.title.trim(), h1: document.querySelectorAll('h1').length, lang: document.documentElement.getAttribute('lang') || '',
    arabic: /[؀-ۿ]/.test(text), dir: getComputedStyle(document.body || document.documentElement).direction,
    images_no_alt: [...document.images].filter(i => vis(i) && !i.hasAttribute('alt')).length,
    unlabeled_fields: fields.filter(e => !labelled(e)).length,
    unnamed_buttons: buttons.filter(b => !(b.innerText || b.value || '').trim() && !named(b) && !b.querySelector('img[alt]:not([alt=""])')).length,
    nav: (() => { const n = performance.getEntriesByType('navigation')[0]; return n ? [Math.round(n.domContentLoadedEventEnd), Math.round(n.loadEventEnd)] : [null, null]; })(),
  };
}"""


def origin_of(url):
    p = urlsplit(url)
    return f'{p.scheme}://{p.netloc}'


def public_url(url):
    """What reports and the ledger may keep: scheme, host and path. Query strings and fragments can carry tokens."""
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, p.path or '/', '', ''))


def validate_url(url, own_origin):
    if not isinstance(url, str) or not 0 < len(url) <= 2000:
        raise ValueError('الرابط فارغ أو طويل جدًّا')
    p = urlsplit(url.strip())
    if p.scheme not in ('http', 'https') or not p.hostname:
        raise ValueError('الرابط يجب أن يبدأ بـ http:// أو https://')
    if origin_of(url.strip()) == own_origin:
        raise ValueError('هذا رابط رقيب نفسه؛ افتح المنصة التي تريد تدقيقها')
    return url.strip()


def _local(host):
    if host in ('localhost',) or host.endswith('.localhost'):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _cookies_for(cookies, url):
    """Keep only cookies the target host would receive; shape them for Playwright."""
    host, out = urlsplit(url).hostname or '', []
    for c in cookies or []:
        if not isinstance(c, dict) or not isinstance(c.get('name'), str) or not isinstance(c.get('value'), str):
            continue
        dom = str(c.get('domain') or host).lstrip('.')
        if not (host == dom or host.endswith('.' + dom)):
            continue
        item = {'name': c['name'][:256], 'value': c['value'][:4096], 'domain': c.get('domain') or host,
                'path': c.get('path') or '/', 'secure': bool(c.get('secure')), 'httpOnly': bool(c.get('httpOnly'))}
        if isinstance(c.get('expires'), (int, float)) and c['expires'] > 0:
            item['expires'] = float(c['expires'])
        out.append(item)
    return out[:200]


def _inspect(page, response, target_origin, problems):
    probe = page.evaluate(DOM_PROBE)
    headers = {k.lower(): v for k, v in (response.headers.items() if response else [])}
    https, local = urlsplit(page.url).scheme == 'https', _local(urlsplit(page.url).hostname or '')
    csp = headers.get('content-security-policy', '')
    dom_ms, load_ms = probe['nav']
    status = response.status if response else None
    rtl_ok = probe['dir'] == 'rtl' or not probe['arabic']
    obs = {
        'load': {'http_status': (status, status is not None and status < 400),
                 'same_origin': ('نعم' if origin_of(page.url) == target_origin else 'لا: ' + public_url(page.url),
                                 origin_of(page.url) == target_origin)},
        'errors': {'console_errors': (problems['console'], problems['console'] == 0),
                   'page_exceptions': (problems['exceptions'], problems['exceptions'] == 0)},
        'network': {'failed_requests': (problems['failed'], problems['failed'] == 0)},
        'structure': {'title': (probe['title'][:120] or '(فارغ)', bool(probe['title'])), 'h1': (probe['h1'], probe['h1'] >= 1),
                      'lang': (probe['lang'] or '(غير محدّدة)', bool(probe['lang']))},
        'direction': {'rtl': (('rtl' if probe['dir'] == 'rtl' else 'ltr') + (' · فيها نص عربي' if probe['arabic'] else ' · لا نص عربي'), rtl_ok)},
        'a11y': {k: (probe[k], probe[k] == 0) for k in ('images_no_alt', 'unlabeled_fields', 'unnamed_buttons')},
        'security': {'https': ('نعم' if https else 'لا' + (' (جهاز محلي)' if local else ''), https or local),
                     'mixed_content': (problems['mixed'], problems['mixed'] == 0),
                     'nosniff': ('موجودة' if headers.get('x-content-type-options', '').lower() == 'nosniff' else 'غير موجودة',
                                 headers.get('x-content-type-options', '').lower() == 'nosniff'),
                     'frame_protection': ('موجودة' if ('x-frame-options' in headers or 'frame-ancestors' in csp) else 'غير موجودة',
                                          'x-frame-options' in headers or 'frame-ancestors' in csp)},
        'speed': {'dom_ready_ms': (dom_ms, dom_ms is not None and dom_ms <= DOM_READY_MS),
                  'load_ms': (load_ms, load_ms is not None and 0 < load_ms <= LOAD_MS)},
    }
    return {cid: {f: {'value': v, 'ok': bool(ok)} for f, (v, ok) in fields.items()} for cid, fields in obs.items()}


def run_site_role(pw, role, url, cookies, gate, emit, folder=None, frame=None):
    target = origin_of(url)
    browser = launch(pw, role)
    try:
        ctx = browser.new_context(locale='ar-SA', viewport={'width': 1280, 'height': 800})
        if cookies:
            ctx.add_cookies(cookies)
        page = ctx.new_page()
        page.set_default_timeout(15000)
        problems = {'console': 0, 'exceptions': 0, 'failed': 0, 'mixed': 0}
        # A6-001: a sub-resource that fails to load is a network problem, counted once there, not a script error.
        page.on('console', lambda m: problems.__setitem__('console', problems['console'] + (
            m.type == 'error' and not m.text.startswith('Failed to load resource'))))
        page.on('pageerror', lambda e: problems.__setitem__('exceptions', problems['exceptions'] + 1))
        page.on('requestfailed', lambda r: problems.__setitem__('failed', problems['failed'] + ('ERR_ABORTED' not in (r.failure or ''))))
        page.on('response', lambda r: problems.__setitem__('failed', problems['failed'] + (r.status >= 400)))
        page.on('request', lambda r: problems.__setitem__('mixed', problems['mixed'] + (
            urlsplit(page.url).scheme == 'https' and r.url.startswith('http://'))))
        # The policy: the top-level page never leaves the target platform. Sub-resources load as the app needs them.
        blocked = []  # top-level navigations the policy refused (e.g. a script sending the page elsewhere)

        def policy(r):
            if (r.request.is_navigation_request() and r.request.frame.parent_frame is None
                    and origin_of(r.request.url) != target and r.request.url != 'about:blank'):
                blocked.append(origin_of(r.request.url))
                return r.abort()
            return r.continue_()
        ctx.route('**/*', policy)
        resp = {}

        def act(step):
            if step['action'] == 'open':
                resp['r'] = page.goto(url, wait_until='load')
                try:
                    page.wait_for_load_state('networkidle', timeout=5000)
                except Exception:  # long-polling apps never go idle; the page is loaded, that is enough
                    pass
        emit(role, ('بصير' if role == 'examiner' else 'برهان') + ' يفتح ' + public_url(url), case='load')
        gate.run(role, 'load', {'action': 'open', 'url': public_url(url)}, act)
        landed = blocked[-1] if blocked else origin_of(page.url)  # Chromium's error page is not a destination
        if blocked or landed != target:  # A2-001: a server redirect is not seen by ctx.route; stop instead of auditing another site
            gate.deny(role, 'load', {'action': 'open', 'url': public_url(page.url)}, 'التحويل خارج المنصة المستهدفة')
            raise ConfigError(f'الرابط يحوّل إلى {landed}، خارج المنصة المستهدفة {target}. '
                              f'لم يُصدر حكم. ابدأ التدقيق من رابط على {landed} إن كانت هي المنصة المقصودة.')
        if frame:
            frame(role, page.screenshot(type='jpeg', quality=60), 'open', 'load')
        out = {}
        gate.run(role, 'structure', {'action': 'inspect'}, lambda s: out.update(_inspect(page, resp.get('r'), target, problems)))
        sha = None
        if folder is not None:
            img = folder / EVIDENCE
            page.screenshot(path=img)
            sha = hashlib.sha256(img.read_bytes()).hexdigest()
        for c in SITE_CASES:
            if frame:
                frame(role, page.screenshot(type='jpeg', quality=60), 'inspect', c['id'])
            emit(role, 'سُجّلت الملاحظة: ' + c['label'], case=c['id'], evidence=EVIDENCE if folder is not None else None)
            time.sleep(0.12)
        return out, sha
    finally:
        browser.close()


def execute_site(url, cookies, folder, emit, ledger, frame=None):
    from playwright.sync_api import sync_playwright
    gate = PolicyGate(ledger, origin=origin_of(url), write=False)  # read-only: open and inspect only
    jar = _cookies_for(cookies, url)
    if jar:
        emit('examiner', f'استُخدمت جلسة الدخول من مستعرض رقيب ({len(jar)} ملف تعريف ارتباط، لا تُحفظ)')
    with sync_playwright() as pw:
        ex, sha = run_site_role(pw, 'examiner', url, jar, gate, emit, folder, frame)
        emit('reviewer', 'برهان يعيد الفحص مستقلًا في متصفح B')
        rv, _ = run_site_role(pw, 'reviewer', url, jar, gate, emit, frame=frame)
    return [{'id': c['id'], 'label': c['label'], 'examiner': ex[c['id']], 'reviewer': rv[c['id']],
             'evidence': EVIDENCE, 'sha256': sha} for c in SITE_CASES]


def plan():
    return [{'id': c['id'], 'label': c['label'], 'fields': [f for f, _, _ in c['fields']]} for c in SITE_CASES]


# ---------------------------------------------------------------- report schema and judge (rule outcomes, not raw values)
def validate(cases):
    if not isinstance(cases, list) or [c.get('id') if isinstance(c, dict) else None for c in cases] != list(SITE_IDS):
        raise ValueError('link audit cases are missing, duplicated or out of order')
    for c, spec in zip(cases, SITE_CASES, strict=True):
        if set(c) != {'id', 'label', 'examiner', 'reviewer', 'evidence', 'sha256'} or c['evidence'] != EVIDENCE:
            raise ValueError(f"case {c['id']}: unexpected fields")
        if not isinstance(c['sha256'], str) or not SHA256.fullmatch(c['sha256']):
            raise ValueError(f"case {c['id']}: sha256 must be 64 hex characters")
        names = {f for f, _, _ in spec['fields']}
        for side in ('examiner', 'reviewer'):
            obs = c[side]
            if not isinstance(obs, dict) or set(obs) != names or any(
                    not isinstance(v, dict) or set(v) != {'value', 'ok'} or not isinstance(v['ok'], bool) for v in obs.values()):
                raise ValueError(f"case {c['id']}: {side} observations must cover {sorted(names)}")


def judge(cases, folder):
    """Per check: both browsers meet the rule -> pass; both break it -> fail (confirmed); they disagree -> review."""
    out = []
    for c, spec in zip(cases, SITE_CASES, strict=True):
        rows, statuses = [], []
        for f, name, rule in spec['fields']:
            ex, rv = c['examiner'][f], c['reviewer'][f]
            st = field_status(True, ex['ok'] == rv['ok'], ex['ok'], rv['ok'])
            statuses.append(st)
            rows.append({'field': f, 'name': name, 'expected': rule, 'examiner': ex['value'], 'reviewer': rv['value'],
                         'examiner_ok': ex['ok'], 'reviewer_ok': rv['ok'], 'status': st})
        valid = evidence_ok(folder, c)
        out.append(case_result(c, case_status(statuses, valid), valid, rows))
    return out
