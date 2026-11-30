"""Link audit (0.8): read-only checks of a real link by BASEER and BURHAN, rule-based verdict, signed report.
A tiny local app stands in for the audited platform; nothing leaves this machine."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import json, os, shutil, subprocess, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from core import IntegrityError, PolicyGate, load_verified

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
        cls.site = HTTPServer(('127.0.0.1', 0), Site)
        threading.Thread(target=cls.site.serve_forever, daemon=True).start()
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
        cls.site.shutdown()
        cls.site.server_close()

    def post(self, body, token=None):
        headers = {'Content-Type': 'application/json', 'Origin': self.base, **({'X-Raqeeb-App': token} if token else {})}
        try:
            with urlopen(Request(self.base + '/api/run?mode=url', method='POST', data=json.dumps(body).encode(), headers=headers)) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def audit(self, body, token=None):
        status, out = self.post(body, token)
        self.assertEqual(status, 202, out)
        for _ in range(300):
            view = json.load(urlopen(f"{self.base}/api/run/{out['id']}"))
            if view['state'] != 'running':
                break
            time.sleep(.2)
        self.assertEqual(view['state'], 'done', view['events'][-1:])
        return out['id'], view['result']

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
