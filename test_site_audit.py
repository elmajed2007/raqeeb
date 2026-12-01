"""Link audit (0.8): read-only checks of a real link by BASEER and BURHAN, rule-based verdict, signed report.
A tiny local app stands in for the audited platform; nothing leaves this machine."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unittest, unittest.mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from gate import PolicyGate
from modes import load_verified
from signing import IntegrityError

HERE = Path(__file__).resolve().parent
GOOD = ('<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><title>فواتير</title></head><body>'
        '<h1>الفواتير</h1><label for="q">بحث</label><input id="q"><button>بحث</button></body></html>')
BAD = ('<!doctype html><html><head><meta charset="utf-8"><title></title></head><body><p>الإجمالي</p>'
       '<img src="/missing.png"><input><button></button><script>console.error("x");nope()</script></body></html>')
TOKEN = 'launch-token-for-tests'


class Site(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/elsewhere':  # a server redirect to another origin (A2-001)
            self.send_response(302)
            self.send_header('Location', f'http://127.0.0.1:{LinkAudit.other.server_port}/good')
            self.end_headers()
            return
        if path == '/jsaway':  # the page itself navigates to another origin after it loads
            body = GOOD.replace('</body>', f'<script>setTimeout(()=>location.href="http://127.0.0.1:{LinkAudit.other.server_port}/good",50)</script></body>')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(body.encode())
            return
        if path == '/one404':  # a clean page whose only problem is one missing image (A6-001)
            body = GOOD.replace('<h1>', '<img alt="شعار" src="/nope.png"><h1>')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('X-Frame-Options', 'DENY')
            self.end_headers()
            self.wfile.write(body.encode())
            return
        if path == '/private':
            body = GOOD if 'sid=s3cret-session' in (self.headers.get('Cookie') or '') else BAD
        else:
            body = {'/good': GOOD, '/bad': BAD}.get(path)
        self.send_response(200 if body else 404)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        if body is GOOD:
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('X-Frame-Options', 'DENY')
        self.end_headers()
        self.wfile.write((body or 'nf').encode())


class LinkAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site, cls.other = HTTPServer(('127.0.0.1', 0), Site), HTTPServer(('127.0.0.1', 0), Site)
        for srv in (cls.site, cls.other):
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        cls.target = f'http://127.0.0.1:{cls.site.server_port}'
        cls.reports = Path(tempfile.mkdtemp()) / 'reports'
        cls.port = 18766
        cls.base = f'http://127.0.0.1:{cls.port}'
        env = dict(os.environ, RAQEEB_REPORTS=str(cls.reports), RAQEEB_CONFIG_DIR=tempfile.mkdtemp(), RAQEEB_APP_TOKEN=TOKEN)
        cls.server = subprocess.Popen([sys.executable, 'run.py', '--port', str(cls.port)], cwd=HERE, env=env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(80):
            try:
                urlopen(cls.base, timeout=.25)
                break
            except OSError:
                time.sleep(.1)

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        cls.server.wait(5)
        for srv in (cls.site, cls.other):
            srv.shutdown()
            srv.server_close()

    def post(self, body, token=None):
        headers = {'Content-Type': 'application/json', 'Origin': self.base, **({'X-Raqeeb-App': token} if token else {})}
        try:
            with urlopen(Request(self.base + '/api/run?mode=url', method='POST', data=json.dumps(body).encode(), headers=headers)) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def follow(self, body, token=None):
        status, out = self.post(body, token)
        self.assertEqual(status, 202, out)
        for _ in range(300):
            view = json.load(urlopen(f"{self.base}/api/run/{out['id']}"))
            if view['state'] != 'running':
                break
            time.sleep(.2)
        return out['id'], view

    def audit(self, body, token=None):
        rid, view = self.follow(body, token)
        self.assertEqual(view['state'], 'done', view['events'][-1:])
        return rid, view['result']

    def test_redirect_to_another_origin_stops_without_a_verdict(self):  # A2-001
        rid, view = self.follow({'url': self.target + '/elsewhere'})
        self.assertEqual(view['state'], 'error')
        self.assertIn(f'127.0.0.1:{self.other.server_port}', view['events'][-1]['label'])
        self.assertIn('لم يُصدر حكم', view['events'][-1]['label'])
        self.assertFalse((self.reports / rid / 'report.json').exists())
        self.assertTrue(any(e['decision'] == 'deny' for e in view['ledger']))

    def test_script_navigation_away_is_blocked_and_named(self):  # A2-001 follow-up: no chrome-error:// as destination
        rid, view = self.follow({'url': self.target + '/jsaway'})
        self.assertEqual(view['state'], 'error')
        last = view['events'][-1]['label']
        self.assertIn(f'127.0.0.1:{self.other.server_port}', last)
        self.assertNotIn('chrome-error', last)
        self.assertTrue(any(e['decision'] == 'deny' for e in view['ledger']))  # the refusal stays visible

    def test_one_missing_image_fails_network_only(self):  # A6-001
        _, r = self.audit({'url': self.target + '/one404'})
        status = {x['id']: x['status'] for x in r['review']}
        self.assertEqual((status['errors'], status['network']), ('pass', 'fail'))

    def test_ai_engine_setting_is_announced_for_links(self):  # A4-002
        headers = {'Content-Type': 'application/json', 'Origin': self.base}
        def engine(name):
            urlopen(Request(self.base + '/api/settings', method='POST', headers=headers,
                            data=json.dumps({'engine': name, 'examiner': {'provider': 'anthropic', 'model': 'm'}}).encode()))
        engine('browser-use')
        try:
            _, r = self.audit({'url': self.target + '/good'})
        finally:
            engine('playwright')
        self.assertTrue(any('لا يُستخدم في تدقيق الروابط' in e['label'] for e in r['events']))
        self.assertIn('فحوص حتمية', r['examiner'])

    def test_room_shows_a_link_audit_as_checks(self):  # A3-001, A4-003: the room through a real link run
        from playwright.sync_api import sync_playwright, expect
        with sync_playwright() as w:
            page = w.chromium.launch(executable_path=os.environ.get('RAQEEB_CHROMIUM') or None).new_page(
                viewport={'width': 1440, 'height': 900})
            page.goto(self.base)
            page.fill('#target-url', self.target + '/good')
            page.click('#audit-go')
            expect(page.locator('#status')).to_have_text('اكتمل التشغيل', timeout=60000)
            page.locator('#timeline li:nth-child(6) button').click()
            expect(page.locator('#panel .row code').first).to_have_text('CHK-01')
            ev = page.locator('#stats .stat').nth(4)
            expect(ev.locator('label')).to_have_text('صور الأدلة')
            expect(ev.locator('b')).to_have_text('1/1')  # one image, not one per check
            expect(page.locator('#timeline li').nth(2)).to_have_class(re.compile(r'\bna\b'))  # no data entry here

    def test_two_model_review_reads_link_reports(self):  # A5-002
        from model_review import assess, minimized
        rid, _ = self.audit({'url': self.target + '/bad'})
        rows = minimized(self.reports / rid / 'report.json')
        self.assertEqual([r['case'] for r in rows][:2], ['load', 'errors'])
        self.assertEqual(rows[1]['observation'], 'breaks_rule')
        answer = json.dumps({'cases': [{'id': r['case'], 'verdict': 'pass'} for r in rows]})
        def fake(url, headers, payload):
            if 'input' in payload:
                return {'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': answer}]}]}
            return {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': answer}]}
        out = assess(rows, {'openai': ('m', 'k'), 'claude': ('m', 'k')}, fake)
        self.assertEqual(out['providers']['claude']['state'], 'reviewed')

    def test_requests_are_validated(self):
        self.assertEqual(self.post({'url': self.base + '/fixture'})[0], 400)  # never audits itself
        self.assertEqual(self.post({'url': 'file:///etc/passwd'})[0], 400)
        # a session may only come from Raqeeb's own window (launch token), never from a web page
        self.assertEqual(self.post({'url': self.target + '/private', 'cookies': []})[0], 403)
        self.assertEqual(self.post({'url': self.target + '/private', 'cookies': []}, 'wrong')[0], 403)

    def test_clean_page_passes_and_broken_page_fails_confirmed_by_both(self):
        rid, good = self.audit({'url': self.target + '/good?token=abc#frag'})
        self.assertEqual((good['type'], good['status']), ('site', 'pass'), [(r['id'], r['status']) for r in good['review']])
        self.assertEqual(good['target'], self.target + '/good')  # query strings and fragments can carry tokens
        self.assertNotIn('token=abc', json.dumps(good))
        _, bad = self.audit({'url': self.target + '/bad'})
        status = {r['id']: r['status'] for r in bad['review']}
        self.assertEqual(bad['status'], 'fail')
        for cid in ('errors', 'network', 'structure', 'direction', 'a11y'):
            self.assertEqual(status[cid], 'fail', cid)  # both browsers saw it: confirmed, not a guess
        self.assertEqual(status['load'], 'pass')
        self.assertTrue(all(e['step']['action'] in ('open', 'inspect') for e in bad['ledger']))  # read-only
        body, review = load_verified(self.reports / rid / 'report.json')  # signed and re-judged
        self.assertEqual([r['status'] for r in review], ['pass'] * 8)

    def test_session_from_raqeeb_browser_is_used_but_never_stored(self):
        cookie = {'name': 'sid', 'value': 's3cret-session', 'domain': '127.0.0.1', 'path': '/', 'httpOnly': True}
        rid, without = self.audit({'url': self.target + '/private'})
        self.assertEqual(without['status'], 'fail')  # the login page
        rid, signed_in = self.audit({'url': self.target + '/private', 'cookies': [cookie]}, TOKEN)
        self.assertEqual(signed_in['status'], 'pass')
        stored = (self.reports / rid / 'report.json').read_text(encoding='utf-8')
        self.assertNotIn('s3cret-session', stored)
        self.assertNotIn('s3cret-session', json.dumps(json.load(urlopen(f'{self.base}/api/run/{rid}'))))

    def test_tampered_link_report_is_refused(self):
        rid, _ = self.audit({'url': self.target + '/good'})
        path = self.reports / rid / 'report.json'
        doc = json.loads(path.read_text(encoding='utf-8'))
        doc['cases'][1]['examiner']['console_errors']['ok'] = False
        copy = self.reports / 'tampered' / 'report.json'
        copy.parent.mkdir(exist_ok=True)
        shutil.copy(self.reports / rid / 'page.png', copy.parent / 'page.png')
        copy.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        with self.assertRaises(IntegrityError):
            load_verified(copy)


class SiteVerdict(unittest.TestCase):
    """site_audit.judge: the outcome of each check compares the two browsers' rule results, never raw values."""
    def cases(self, ex_ok, rv_ok):  # all eight checks, every field with the same outcome
        from site_audit import SITE_CASES
        side = lambda spec, ok: {f: {'value': 'x', 'ok': ok} for f, _, _ in spec['fields']}
        return [{'id': spec['id'], 'label': spec['label'], 'examiner': side(spec, ex_ok), 'reviewer': side(spec, rv_ok),
                 'evidence': 'page.png', 'sha256': hashlib.sha256(b'img').hexdigest()} for spec in SITE_CASES]

    def judge(self, ex_ok, rv_ok, image=b'img'):
        from site_audit import judge as judge_site, validate as validate_site_cases
        folder = Path(tempfile.mkdtemp())
        (folder / 'page.png').write_bytes(image)
        cases = self.cases(ex_ok, rv_ok)
        validate_site_cases(cases)
        return {r['status'] for r in judge_site(cases, folder)}.pop()

    def test_agreement_matrix(self):
        self.assertEqual(self.judge(True, True), 'pass')
        self.assertEqual(self.judge(False, False), 'fail')  # confirmed by both
        self.assertEqual(self.judge(True, False), 'review')  # disagreement is never a defect
        self.assertEqual(self.judge(False, True), 'review')
        self.assertEqual(self.judge(True, True, image=b'swapped'), 'review')  # evidence that does not verify


class AppToken(unittest.TestCase):
    def test_second_launch_reuses_the_running_servers_token(self):  # A2-002
        import desktop
        data, url = Path(tempfile.mkdtemp()), 'http://127.0.0.1:1/'
        first = desktop.app_token(data, 1, url)
        self.assertEqual(oct((data / 'app-token-1').stat().st_mode & 0o777), '0o600')
        with unittest.mock.patch.object(desktop, 'serving', return_value=True):
            self.assertEqual(desktop.app_token(data, 1, url), first)  # same server, same token
        self.assertNotEqual(desktop.app_token(data, 1, url), first)  # a new server gets a new one


class Gate(unittest.TestCase):
    def test_open_stays_on_the_target_platform(self):
        ledger = []
        gate = PolicyGate(ledger, origin='https://erp.example')
        self.assertIsNone(gate.check({'action': 'open', 'url': 'https://erp.example/web'}))
        self.assertIsNotNone(gate.check({'action': 'open', 'url': 'https://erp.example.evil/web'}))
        self.assertIsNotNone(gate.check({'action': 'open', 'url': 'https://other.example/'}))
        self.assertIsNotNone(PolicyGate([]).check({'action': 'inspect'}))  # not outside a link audit


if __name__ == '__main__':
    unittest.main()
