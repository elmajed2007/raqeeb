import os, argparse, json, re, threading, uuid
from pathlib import Path
from wsgiref.simple_server import make_server, WSGIServer
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs

from fixture import CASE_IDS, SCENARIOS
from modes import BY_NAME, Context, Forbidden, Request
from signing import public_key, fingerprint, sign
from verdict import now, overall

ROOT = Path(__file__).resolve().parent
REPORTS = Path(os.environ.get('RAQEEB_REPORTS') or ROOT / 'reports')
ORIGIN = ''
RUNS = {}
LOCK = threading.Lock()
KEEP_RUNS = 50
FILES = {'report.json', 'error.json', 'page.png'} | {c + '.png' for c in CASE_IDS}
FONTS = {p.name for p in (ROOT / 'raq' / 'fonts').glob('*.woff2')}
VERSION = SCENARIOS['version']
APP_TOKEN = os.environ.get('RAQEEB_APP_TOKEN', '')  # Raqeeb's own window may hand over its browser session


_URL_TAIL = re.compile(r'(https?://[^\s?#"\'<>]+)[?#][^\s"\'<>]*')


def _redact(text, secrets):
    """Query strings and fragments may carry tokens (site_audit.public_url): cut them from every URL. Then remove
    every secret value this run handled (platform password, cookie values)."""
    text = _URL_TAIL.sub(r'\1?…', text)
    for v in secrets:
        if isinstance(v, str) and v:
            text = text.replace(v, '••••') if len(v) >= 4 else text
    return text


def execute(rid, mode, args):
    """Run one audit through its mode (modes.py). Every outcome leaves a signed file on disk: report.json with a
    verdict, or error.json saying where and why the run stopped (A-ARCH-4)."""
    events, ledger, started = [], [], now()

    def emit(actor, label, case=None, evidence=None):
        with LOCK:
            events.append({'actor': actor, 'label': label, 'at': now(), 'case': case, 'evidence': evidence})
            RUNS[rid]['events'] = list(events)

    def frame(actor, jpeg, action=None, case=None):
        with LOCK:
            RUNS[rid]['frame'] = jpeg
            RUNS[rid]['live'] = {'actor': actor, 'seq': RUNS[rid].get('live', {}).get('seq', 0) + 1,
                                 'action': action, 'case': case}

    folder = REPORTS / rid
    ctx = Context(run=rid, folder=folder, emit=emit, ledger=ledger, frame=frame, origin=ORIGIN)
    try:  # A1-001: every failure, the folder included, ends in a terminal state
        folder.mkdir(parents=True, exist_ok=False)
        cases, extra = mode.run(ctx, args)
        mode.validate(cases)
        review = mode.judge(cases, folder)
        code, label = overall(review)
        emit('done', 'أُصدر التقرير الموقّع')
        body = {'version': VERSION, 'run': rid, 'mode': args.get('scenario', mode.names[0]), 'status': code,
                'status_label': label, **extra, 'started_at': started, 'finished_at': now(),
                'cases': cases, 'review': review, 'events': events, 'ledger': ledger}
        result = sign(body, REPORTS)
        (folder / 'report.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        with LOCK:
            RUNS[rid].update(state='done', result=result)
    except Exception as e:
        from settings import ConfigError
        if isinstance(e, ConfigError):
            message = ('توقّف التدقيق: ' if mode.type == 'site' else 'تعذّر بدء التشغيل: ') + str(e)
        else:  # the first line of the error, secrets removed, so the user can act on it
            first = (str(e).strip().splitlines() or [''])[0][:240]
            if any(isinstance(v, str) and 0 < len(v) < 4 and v in first for v in ctx.secrets):
                first = ''  # a secret too short to cut out safely: show the error type only
            message = 'تعذّر إكمال التشغيل: ' + type(e).__name__ + (' — ' + first if first else '')
        message = _redact(message, ctx.secrets)
        emit('error', message)
        try:
            with LOCK:
                target = RUNS[rid].get('target')
            body = {'version': VERSION, 'run': rid, 'type': mode.type, 'target': target, 'status': 'error', 'message': message,
                    'error': type(e).__name__, 'started_at': started, 'finished_at': now(),
                    'events': [dict(ev, label=_redact(ev['label'], ctx.secrets)) for ev in events], 'ledger': ledger}
            folder.mkdir(parents=True, exist_ok=True)
            (folder / 'error.json').write_text(json.dumps(sign(body, REPORTS), ensure_ascii=False, indent=2), encoding='utf-8')
        except Exception:
            pass  # the in-memory view below still says what happened
    finally:
        ctx.secrets.clear()
        with LOCK:
            if RUNS[rid]['state'] == 'running':
                RUNS[rid]['state'] = 'error'
                RUNS[rid]['ledger'] = list(ledger)  # what the gate allowed and refused stays visible after a stop
            RUNS[rid].pop('frame', None)
            finished = [k for k, v in RUNS.items() if v['state'] != 'running']
            for k in finished[:-KEEP_RUNS]:
                RUNS.pop(k, None)


def test_model(mid):
    """Ask one registry model for a one-word reply. Never returns or logs the key; errors are named, not dumped."""
    from urllib.error import HTTPError, URLError
    import llm, settings
    m = settings.find_model(settings.load(), mid) if isinstance(mid, str) else None
    if not m:
        return {'ok': False, 'error': 'نموذج غير موجود'}
    key, _ = settings.KeyStore().model_key(m)
    if not key and llm.needs_key(m):
        return {'ok': False, 'error': 'لا يوجد مفتاح لهذا النموذج'}
    try:
        reply = llm.chat(m, key or '', 'Reply with the single word OK.', 'ping', 16,
                         lambda u, h, p: llm.http(u, h, p, timeout=30))
    except HTTPError as e:
        return {'ok': False, 'error': f'رفضت الخدمة الطلب (HTTP {e.code})' + (' — تحقّق من المفتاح' if e.code in (401, 403) else
                                                                           ' — تحقّق من معرّف النموذج' if e.code == 404 else '')}
    except (URLError, OSError):
        return {'ok': False, 'error': 'تعذّر الوصول إلى الخدمة — تحقّق من العنوان والاتصال'}
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return {'ok': False, 'error': 'ردّ غير متوقع من الخدمة'}
    return {'ok': True, 'reply': ' '.join(str(reply).split())[:40] or '(فارغ)'}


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


HOST_MSG = ('<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><title>رقيب</title>'
            '<p>افتح رقيب من العنوان المحلي المعتمد: <a href="{0}/">{0}/</a></p></html>')


def serve(env, start):
    path, method = env['PATH_INFO'], env['REQUEST_METHOD']

    def response(body, status='200 OK', kind='text/html; charset=utf-8', extra=()):
        if isinstance(body, str):
            body = body.encode()
        start(status, [*extra, ('Content-Type', kind), ('Content-Length', str(len(body))), ('Cache-Control', 'no-store'),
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
    if method == 'GET' and path in ('/', '/fixture', '/dashboard', '/report', '/style.css', '/app.js', '/room.js', '/robots.js',
                                    '/fixture.js', '/dashboard.js', '/report.js', '/icon.svg'):
        name = {'/': 'index.html', '/fixture': 'fixture.html', '/dashboard': 'dashboard.html', '/report': 'report.html'}.get(path, path[1:])
        kind = ('application/javascript; charset=utf-8' if name.endswith('.js') else
                'text/css; charset=utf-8' if name.endswith('.css') else
                'image/svg+xml' if name.endswith('.svg') else 'text/html; charset=utf-8')
        return response((ROOT / 'raq' / name).read_bytes(), kind=kind)
    if method == 'GET' and path == '/api/info':  # which examiner is active; never a key
        from settings import effective
        cfg = effective()
        pub = public_key(REPORTS)  # the public half only: anyone may check a report with it, nobody can sign
        return js({'version': VERSION, 'engine': cfg['engine'],
                   'model': f"{cfg['provider']}:{cfg['model']}" if cfg['engine'] == 'browser-use' and cfg['model'] else '',
                   'sign_key': pub, 'sign_fingerprint': fingerprint(pub)})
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
    if path == '/api/models/test' and method == 'POST':  # one tiny call to the chosen model, started by the user
        if env.get('HTTP_ORIGIN') != ORIGIN:
            return js({'error': 'الطلب يجب أن يأتي من لوحة رقيب المحلية'}, '403 Forbidden')
        try:
            body = read_json(env, 1024)
        except (ValueError, AttributeError) as e:
            return js({'error': str(e)}, '400 Bad Request')
        return js(test_model(body.get('id')))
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
        if set(args) != {'mode'} or len(args['mode']) != 1 or args['mode'][0] not in BY_NAME:  # A2-001
            return js({'error': 'سيناريو غير معروف'}, '400 Bad Request')
        mode = BY_NAME[args['mode'][0]]
        try:
            body = read_json(env, 65536) if int(env.get('CONTENT_LENGTH') or 0) else {}
            run_args, plan = mode.prepare(Request(args['mode'][0], body, env.get('HTTP_X_RAQEEB_APP'), APP_TOKEN, ORIGIN))
        except Forbidden as e:
            return js({'error': str(e)}, '403 Forbidden')
        except (ValueError, AttributeError) as e:
            return js({'error': str(e)}, '400 Bad Request')
        rid = uuid.uuid4().hex
        with LOCK:
            if any(r['state'] == 'running' for r in RUNS.values()):
                return js({'error': 'سيناريو قيد التنفيذ'}, '409 Conflict')
            RUNS[rid] = {'state': 'running', 'events': [], **(plan or {})}
        threading.Thread(target=execute, args=(rid, mode, run_args), daemon=True).start()
        return js({'id': rid}, '202 Accepted')
    if method == 'GET' and path == '/api/runs':  # the reports dashboard: every run on disk, verified and re-judged
        import history
        pub = public_key(REPORTS)
        with LOCK:
            running = any(v['state'] == 'running' for v in RUNS.values())
        return js({'runs': history.runs(REPORTS), 'sign_fingerprint': fingerprint(pub), 'running': running})
    if method == 'GET' and path == '/api/runs.csv':
        import history
        return response(history.to_csv(history.runs(REPORTS)), kind='text/csv; charset=utf-8',
                        extra=[('Content-Disposition', 'attachment; filename="raqeeb-runs.csv"')])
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
        elif parts[3] == 'detail':  # one run's report page, from the verified report only
            import history
            d = history.detail(REPORTS, rid)
            if d:
                return js(d)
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
