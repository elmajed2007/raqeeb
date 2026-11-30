import os, argparse, json, re, threading, uuid
from pathlib import Path
from wsgiref.simple_server import make_server, WSGIServer
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs

from core import (CASE_IDS, SCENARIOS, judge, judge_platform, judge_site, now, overall, sign, validate_cases,
                  validate_platform_cases, validate_site_cases)

ROOT = Path(__file__).resolve().parent
REPORTS = Path(os.environ.get('RAQEEB_REPORTS') or ROOT / 'reports')
ORIGIN = ''
RUNS = {}
LOCK = threading.Lock()
KEEP_RUNS = 50
FILES = {'report.json', 'page.png'} | {c + '.png' for c in CASE_IDS}
FONTS = {p.name for p in (ROOT / 'raq' / 'fonts').glob('*.woff2')}
VERSION = SCENARIOS['version']
APP_TOKEN = os.environ.get('RAQEEB_APP_TOKEN', '')  # Raqeeb's own window may hand over its browser session


def execute(rid, mode, url=None, cookies=None, platform=None, confirmed=False):
    events, ledger, started = [], [], now()

    def emit(actor, label, case=None, evidence=None):
        with LOCK:
            events.append({'actor': actor, 'label': label, 'at': now(), 'case': case, 'evidence': evidence})
            RUNS[rid]['events'] = list(events)

    try:  # A1-001: every failure, the folder included, ends in a terminal state
        folder = REPORTS / rid
        folder.mkdir(parents=True, exist_ok=False)
        def frame(actor, jpeg, action=None, case=None):
            with LOCK:
                RUNS[rid]['frame'] = jpeg
                RUNS[rid]['live'] = {'actor': actor, 'seq': RUNS[rid].get('live', {}).get('seq', 0) + 1,
                                     'action': action, 'case': case}

        if mode == 'platform':  # sign in, enter data, check its effect (ADR-003)
            from platform_audit import execute_platform
            pid, p = platform
            emit('examiner', f"المنصة: {p['name']} · {p['origin']}")
            cases = execute_platform(pid, p, rid[:6], folder, emit, ledger, frame, confirmed)
            emit('reviewer', 'مطابقة ما رآه بصير وبرهان مع القيم المرجعية وبصمات الأدلة')
            validate_platform_cases(cases)
            review = judge_platform(cases, folder)
            extra = {'type': 'platform', 'platform': pid, 'target': p['origin'], 'platform_name': p['name'],
                     'writes_confirmed': bool(confirmed),
                     'environment': 'منصة حقيقية بحساب المستخدم' + (' · أكّد المستخدم الكتابة لهذا التشغيل' if confirmed else ' · قراءة فقط'),
                     'examiner': 'Playwright / Chromium (متصفح A) · دخول وإدخال بيانات بخطوات ملف المنصة',
                     'reviewer': 'متصفح B مستقل يقرأ الأثر فقط دون تكرار الإدخال + قيم مرجعية، ليس نموذج ذكاء اصطناعي'}
        elif mode == 'url':  # read-only audit of the link the user opened; cookies live only in this call
            from site_audit import execute_site, public_url
            from settings import effective
            if effective()['engine'] == 'browser-use':
                emit('examiner', 'تنبيه: محرك الذكاء الاصطناعي المختار لا يُستخدم في تدقيق الروابط في هذا الإصدار؛ الفحوص حتمية')
            cases = execute_site(url, cookies, folder, emit, ledger, frame)
            cookies = None
            emit('reviewer', 'مطابقة نتيجتي الفحص في المتصفحين مع القواعد وبصمة الدليل')
            validate_site_cases(cases)
            review = judge_site(cases, folder)
            extra = {'type': 'site', 'target': public_url(url),
                     'environment': 'تدقيق قراءة فقط لرابط حقيقي: فتح وفحص دون نقر أو إدخال أو إرسال',
                     'examiner': 'Playwright / Chromium (متصفح A) · فحوص حتمية',
                     'reviewer': 'إعادة الفحص مستقلًّا في متصفح B + قواعد حتمية، ليست نموذج ذكاء اصطناعي'}
        else:
            from engine import execute as run_engine
            cases = run_engine(ORIGIN, mode, folder, emit, ledger, frame)
            emit('reviewer', 'مطابقة الملاحظات مع المرجع الحتمي وبصمات الأدلة')
            validate_cases(cases)
            review = judge(cases, folder)
            extra = {'environment': 'محاكاة محلية مع بيانات اصطناعية', 'examiner': examiner_label(),
                     'reviewer': 'إعادة تنفيذ مستقلة في متصفح B + مرجع حتمي، ليست نموذج ذكاء اصطناعي'}
        code, label = overall(review)
        emit('done', 'أُصدر التقرير الموقّع')
        body = {'version': VERSION, 'run': rid, 'mode': mode, 'status': code, 'status_label': label, **extra,
                'started_at': started, 'finished_at': now(),
                'cases': cases, 'review': review, 'events': events, 'ledger': ledger}
        result = sign(body, REPORTS)
        (folder / 'report.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        with LOCK:
            RUNS[rid].update(state='done', result=result)
    except Exception as e:
        from settings import ConfigError
        emit('error', (('توقّف التدقيق: ' if mode == 'url' else 'تعذّر بدء التشغيل: ') + str(e))
             if isinstance(e, ConfigError) else 'تعذّر إكمال التشغيل: ' + type(e).__name__)
    finally:
        with LOCK:
            if RUNS[rid]['state'] == 'running':
                RUNS[rid]['state'] = 'error'
                RUNS[rid]['ledger'] = list(ledger)  # what the gate allowed and refused stays visible after a stop
            RUNS[rid].pop('frame', None)
            finished = [k for k, v in RUNS.items() if v['state'] != 'running']
            for k in finished[:-KEEP_RUNS]:
                RUNS.pop(k, None)


def read_json(env, limit):
    if not env.get('CONTENT_TYPE', '').startswith('application/json'):
        raise ValueError('صيغة غير مدعومة')
    size = int(env.get('CONTENT_LENGTH') or 0)
    if not 0 < size <= limit:
        raise ValueError('حجم الطلب غير مقبول')
    body = json.loads(env['wsgi.input'].read(size))
    if not isinstance(body, dict):
        raise ValueError('صيغة غير صالحة')
    return body


def examiner_label():  # provider and model only, never a key
    from settings import effective
    cfg = effective()
    if cfg['engine'] == 'browser-use':
        return f"نموذج {cfg['provider']}:{cfg['model']} عبر browser-use خلف بوابة السياسات (متصفح A)"
    return 'Playwright / Chromium (متصفح A)'


HOST_MSG = ('<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><title>رقيب</title>'
            '<p>افتح رقيب من العنوان المحلي المعتمد: <a href="{0}/">{0}/</a></p></html>')


def serve(env, start):
    path, method = env['PATH_INFO'], env['REQUEST_METHOD']

    def response(body, status='200 OK', kind='text/html; charset=utf-8'):
        if isinstance(body, str):
            body = body.encode()
        start(status, [('Content-Type', kind), ('Content-Length', str(len(body))), ('Cache-Control', 'no-store'),
                       ('X-Content-Type-Options', 'nosniff'), ('X-Frame-Options', 'DENY'),
                       ('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; "
                        "img-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")])
        return [body]

    def js(x, status='200 OK'):
        return response(json.dumps(x, ensure_ascii=False), status, 'application/json; charset=utf-8')

    if env.get('HTTP_HOST') != ORIGIN.split('//')[1]:  # A2-002: Arabic message, guard kept
        return response(HOST_MSG.format(ORIGIN), '400 Bad Request')
    if method == 'GET' and path.startswith('/fonts/') and path[7:] in FONTS:
        return response((ROOT / 'raq' / 'fonts' / path[7:]).read_bytes(), kind='font/woff2')
    if method == 'GET' and path == '/api/scenarios':  # labels and observed fields for the control room
        return js({'version': VERSION, 'cases': [{'id': c['id'], 'label': c['label'], 'fields': c['fields']}
                                                 for c in SCENARIOS['cases']]})
    if method == 'GET' and path in ('/', '/fixture', '/style.css', '/app.js', '/room.js', '/robots.js', '/fixture.js', '/icon.svg'):
        name = {'/': 'index.html', '/fixture': 'fixture.html'}.get(path, path[1:])
        kind = ('application/javascript; charset=utf-8' if name.endswith('.js') else
                'text/css; charset=utf-8' if name.endswith('.css') else
                'image/svg+xml' if name.endswith('.svg') else 'text/html; charset=utf-8')
        return response((ROOT / 'raq' / name).read_bytes(), kind=kind)
    if method == 'GET' and path == '/api/info':  # which examiner is active; never a key
        from settings import effective
        cfg = effective()
        return js({'version': VERSION, 'engine': cfg['engine'],
                   'model': f"{cfg['provider']}:{cfg['model']}" if cfg['engine'] == 'browser-use' else ''})
    if path == '/api/settings':
        import settings
        if method == 'GET':
            return js(settings.public_view())
        if method == 'POST':
            if env.get('HTTP_ORIGIN') != ORIGIN:
                return js({'error': 'الطلب يجب أن يأتي من لوحة رقيب المحلية'}, '403 Forbidden')
            if not env.get('CONTENT_TYPE', '').startswith('application/json'):
                return js({'error': 'صيغة غير مدعومة'}, '415 Unsupported Media Type')
            try:
                size = int(env.get('CONTENT_LENGTH') or 0)
                if not 0 < size <= 8192:
                    raise ValueError('حجم الطلب غير مقبول')
                body = json.loads(env['wsgi.input'].read(size))
                if not isinstance(body, dict):
                    raise ValueError('صيغة غير صالحة')
                with LOCK:
                    if any(r['state'] == 'running' for r in RUNS.values()):
                        return js({'error': 'لا يمكن تغيير الإعدادات أثناء التشغيل'}, '409 Conflict')
                settings.apply(body)
            except (ValueError, AttributeError) as e:
                return js({'error': str(e)}, '400 Bad Request')
            return js(settings.public_view())
    if path == '/api/platforms' and method == 'GET':
        from platform_audit import platforms, public
        try:
            return js({'platforms': [public(k, v) for k, v in platforms().items()]})
        except ValueError as e:
            return js({'platforms': [], 'error': str(e)})
    if path == '/api/sites':  # platform sign-ins: usernames shown, passwords write-only
        import settings
        if method == 'POST':
            if env.get('HTTP_ORIGIN') != ORIGIN:
                return js({'error': 'الطلب يجب أن يأتي من لوحة رقيب المحلية'}, '403 Forbidden')
            try:
                body = read_json(env, 4096)
                if body.get('delete'):
                    settings.delete_site(str(body.get('origin', '')))
                else:
                    pw = body.get('password')
                    settings.set_site(body.get('origin'), body.get('username'), pw if isinstance(pw, str) and pw else None)
            except (ValueError, AttributeError) as e:
                return js({'error': str(e)}, '400 Bad Request')
        return js({'sites': settings.sites()})
    if method == 'POST' and path == '/api/run':
        if env.get('HTTP_ORIGIN') != ORIGIN:
            return js({'error': 'الطلب يجب أن يأتي من لوحة رقيب المحلية'}, '403 Forbidden')
        args = parse_qs(env.get('QUERY_STRING', ''), keep_blank_values=True)
        if set(args) != {'mode'} or len(args['mode']) != 1 or args['mode'][0] not in ('normal', 'fault', 'url', 'platform'):  # A2-001
            return js({'error': 'سيناريو غير معروف'}, '400 Bad Request')
        mode, url, cookies, plan, platform, confirmed = args['mode'][0], None, None, None, None, False
        if mode == 'platform':
            from platform_audit import platforms, plan as platform_plan, writes
            try:
                req = read_json(env, 4096)
                if set(req) - {'platform', 'confirm_write'}:
                    raise ValueError('صيغة غير صالحة')
                found = platforms()
                if req.get('platform') not in found:
                    raise ValueError('منصة غير معروفة')
                platform = (req['platform'], found[req['platform']])
                confirmed = req.get('confirm_write') is True
                if writes(platform[1]) and not confirmed:  # ADR-003: production writes need an explicit yes, every run
                    raise ValueError('هذا التشغيل يُدخل بيانات في المنصة؛ أكّد الكتابة أولًا')
                from settings import ConfigError, site_login
                try:
                    site_login(platform[1]['origin'])  # say it now, not after the browsers start
                except ConfigError as e:
                    raise ValueError(str(e)) from None
            except (ValueError, AttributeError) as e:
                return js({'error': str(e)}, '400 Bad Request')
            plan = {'plan': platform_plan(platform[1]), 'target': platform[1]['origin']}
        if mode == 'url':
            from site_audit import validate_url, plan as site_plan, public_url
            try:
                if not env.get('CONTENT_TYPE', '').startswith('application/json'):
                    raise ValueError('صيغة غير مدعومة')
                size = int(env.get('CONTENT_LENGTH') or 0)
                if not 0 < size <= 65536:
                    raise ValueError('حجم الطلب غير مقبول')
                req = json.loads(env['wsgi.input'].read(size))
                if not isinstance(req, dict) or set(req) - {'url', 'cookies'}:
                    raise ValueError('صيغة غير صالحة')
                url = validate_url(req.get('url'), ORIGIN)
                cookies = req.get('cookies')
                if cookies is not None:  # only Raqeeb's own window, with its launch token, may hand over a session
                    sent = env.get('HTTP_X_RAQEEB_APP')
                    if not APP_TOKEN or sent != APP_TOKEN:
                        return js({'error': 'نافذة رقيب هذه لا تطابق خادم رقيب العامل؛ أغلق كل نوافذ رقيب وافتحه من جديد'
                                   if sent else 'جلسة الدخول تُمرَّر من مستعرض رقيب فقط'}, '403 Forbidden')
                    if not isinstance(cookies, list):
                        raise ValueError('صيغة غير صالحة')
            except (ValueError, AttributeError) as e:
                return js({'error': str(e)}, '400 Bad Request')
            plan = {'plan': site_plan(), 'target': public_url(url)}
        rid = uuid.uuid4().hex
        with LOCK:
            if any(r['state'] == 'running' for r in RUNS.values()):
                return js({'error': 'سيناريو قيد التنفيذ'}, '409 Conflict')
            RUNS[rid] = {'state': 'running', 'events': [], **(plan or {})}
        threading.Thread(target=execute, args=(rid, mode, url, cookies, platform, confirmed), daemon=True).start()
        return js({'id': rid}, '202 Accepted')
    parts = path.strip('/').split('/')
    if method == 'GET' and len(parts) in (3, 4) and parts[:2] == ['api', 'run']:
        rid = parts[2]
        if len(rid) != 32 or any(c not in '0123456789abcdef' for c in rid):
            return response('غير موجود', '404 Not Found')
        if len(parts) == 3:
            with LOCK:
                view = RUNS.get(rid)
                if view:
                    return js({k: v for k, v in view.items() if k != 'frame'})
        elif parts[3] == 'live':  # latest live frame, kept in memory only
            with LOCK:
                jpeg = (RUNS.get(rid) or {}).get('frame')
            if jpeg:
                return response(jpeg, kind='image/jpeg')
        elif parts[3] == 'audit.md':  # the skill-format audit report, built from the verified signed report
            f = REPORTS / rid / 'report.json'
            if f.is_file():
                import audit_report
                try:
                    return response(audit_report.build(f).encode(), kind='text/markdown; charset=utf-8')
                except ValueError as e:
                    return js({'error': 'التقرير لا يُتحقق منه: ' + str(e)}, '409 Conflict')
        elif parts[3] in FILES or re.fullmatch(r'[a-z][a-z0-9_]{0,40}\.png', parts[3]):
            f = REPORTS / rid / parts[3]
            if f.is_file():
                return response(f.read_bytes(), kind='application/json; charset=utf-8' if f.suffix == '.json' else 'image/png')
    return response('غير موجود', '404 Not Found')


class Threaded(ThreadingMixIn, WSGIServer):
    daemon_threads = True


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8765)
    a = ap.parse_args()
    ORIGIN = f'http://127.0.0.1:{a.port}'
    if os.environ.get('RAQEEB_LAB', '1') != '0':  # the built-in test platform, one port up (ADR-003)
        import lab
        try:
            lab_server = make_server('127.0.0.1', a.port + 1, lab.app, server_class=Threaded)
            os.environ['RAQEEB_LAB_ORIGIN'] = f'http://127.0.0.1:{a.port + 1}'
            threading.Thread(target=lab_server.serve_forever, daemon=True).start()
        except OSError:
            print(f'RAQEEB test platform not started: port {a.port + 1} is in use', flush=True)
    with make_server('127.0.0.1', a.port, serve, server_class=Threaded) as server:
        print('RAQEEB ' + VERSION + ' ' + ORIGIN, flush=True)
        server.serve_forever()
