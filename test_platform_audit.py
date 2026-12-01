"""Platform audit (0.9): sign in with saved credentials, enter data (only after the run was confirmed), analyse,
and let BURHAN verify the effect read-only. The built-in test platform (lab.py) stands in for the real one."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from gate import PolicyGate

HERE = Path(__file__).resolve().parent
PORT = 18820
BASE, LAB = f'http://127.0.0.1:{PORT}', f'http://127.0.0.1:{PORT + 1}'
PASSWORD = 'raqeeb-lab'


class PlatformAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reports = Path(tempfile.mkdtemp()) / 'reports'
        cls.server = subprocess.Popen([sys.executable, 'run.py', '--port', str(PORT)], cwd=HERE,
                                      env=dict(os.environ, RAQEEB_REPORTS=str(cls.reports), RAQEEB_CONFIG_DIR=tempfile.mkdtemp()),
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(80):
            try:
                urlopen(BASE, timeout=.25)
                break
            except OSError:
                time.sleep(.1)

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        cls.server.wait(5)

    def call(self, path, body=None):
        req = Request(BASE + path, method='POST' if body is not None else 'GET',
                      data=json.dumps(body).encode() if body is not None else None,
                      headers={'Content-Type': 'application/json', 'Origin': BASE})
        try:
            with urlopen(req) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def run_platform(self, pid):
        status, out = self.call('/api/run?mode=platform', {'platform': pid, 'confirm_write': True})
        self.assertEqual(status, 202, out)
        for _ in range(400):
            _, view = self.call('/api/run/' + out['id'])
            if view['state'] != 'running':
                break
            time.sleep(.25)
        return out['id'], view

    def save_login(self, password=PASSWORD):
        return self.call('/api/sites', {'origin': LAB, 'username': 'demo', 'password': password})

    def test_1_needs_saved_credentials_and_a_confirmation(self):
        self.assertEqual({p['id'] for p in self.call('/api/platforms')[1]['platforms']}, {'lab-normal', 'lab-fault'})
        status, out = self.call('/api/run?mode=platform', {'platform': 'lab-normal', 'confirm_write': True})
        self.assertEqual(status, 400)
        self.assertIn('لا توجد بيانات دخول', out['error'])
        self.save_login()
        status, out = self.call('/api/run?mode=platform', {'platform': 'lab-normal'})  # writes need a fresh yes
        self.assertEqual(status, 400)
        self.assertIn('أكّد الكتابة', out['error'])
        _, sites = self.call('/api/sites')
        self.assertEqual(sites['sites'], [{'origin': LAB, 'username': 'demo', 'password_saved': True}])
        self.assertNotIn(PASSWORD, json.dumps(sites))  # the password is write-only

    def test_2_healthy_platform_passes_and_the_password_stays_out(self):
        self.save_login()
        rid, view = self.run_platform('lab-normal')
        self.assertEqual(view['state'], 'done', view['events'][-1:])
        r = view['result']
        self.assertEqual((r['type'], r['status']), ('platform', 'pass'), [(x['id'], x['status']) for x in r['review']])
        stored = (self.reports / rid / 'report.json').read_text(encoding='utf-8')
        self.assertNotIn(PASSWORD, stored)
        logins = [e for e in r['ledger'] if e['step']['action'] == 'login']
        # BASEER in browser A; BURHAN through the read-only API, then in browser B for the fields the API does not cover
        self.assertEqual([(e['actor'], e['step']['password']) for e in logins],
                         [('examiner', '••••'), ('reviewer', '••••'), ('reviewer', '••••')])
        rpc = [e for e in r['ledger'] if e['step']['action'] == 'rpc']
        self.assertTrue(rpc and all(e['actor'] == 'reviewer' and e['decision'] == 'allow' for e in rpc))
        self.assertEqual({e['step']['method'] for e in rpc}, {'search_count', 'search_read'})
        channels = {(c['id'], f): ch for c in r['cases'] for f, ch in c['channels'].items()}
        self.assertEqual(channels[('create_invoice', 'total')], 'odoo-rpc')
        self.assertEqual(channels[('signin', 'heading')], 'ui')
        # BURHAN only read: no fill/click of his in the ledger
        self.assertFalse([e for e in r['ledger'] if e['actor'] == 'reviewer' and e['step']['action'] in ('fill', 'click')])

    def test_3_faults_are_confirmed_by_both_and_reported_in_the_skill_format(self):
        self.save_login()
        rid, view = self.run_platform('lab-fault')
        status = {x['id']: x['status'] for x in view['result']['review']}
        self.assertEqual(status, {'signin': 'pass', 'create_invoice': 'fail', 'analysis': 'fail', 'reject_zero': 'fail'})
        total = next(f for f in view['result']['review'][1]['fields'] if f['field'] == 'total')
        self.assertEqual((total['expected'], total['examiner'], total['reviewer']), ('360', '120', '120'))
        # the footer is a page defect: the page shows 120, the stored invoices add up to 170, the reference is 460.
        # Two channels that cannot share a mistake both contradict the reference -> a confirmed defect, not "review".
        total_sum = next(f for f in view['result']['review'][2]['fields'] if f['field'] == 'sum')
        self.assertEqual((total_sum['examiner'], total_sum['reviewer'], total_sum['channel'], total_sum['status']),
                         ('120', '170', 'odoo-rpc', 'fail'))
        md = urlopen(f'{BASE}/api/run/{rid}/audit.md').read().decode()
        for part in ('## 1. الملخص التنفيذي', '## 7. سجل الملاحظات', '## 13. بوابة الاعتماد', 'غير جاهز', 'INDEPENDENTLY-CONFIRMED',
                     'UNVERIFIED'):
            self.assertIn(part, md)
        self.assertIn('عرضت الواجهة «120» وخُزّن في المنصة «170»', md)
        self.assertIn('Ed25519', md)

    def test_4_wrong_password_stops_with_a_clear_message(self):
        self.save_login('wrong-password')
        rid, view = self.run_platform('lab-normal')
        self.assertEqual(view['state'], 'error')
        self.assertIn('تعذّر الدخول', view['events'][-1]['label'])
        # a stopped run still leaves a signed record on disk, without the password
        stopped = (self.reports / rid / 'error.json').read_text(encoding='utf-8')
        doc = json.loads(stopped)
        self.assertEqual((doc['status'], doc['type'], doc['integrity']['alg']), ('error', 'platform', 'Ed25519'))
        self.assertIn('تعذّر الدخول', doc['message'])
        self.assertNotIn('wrong-password', stopped)
        self.save_login()


class Gate(unittest.TestCase):
    def test_writes_only_when_confirmed_and_never_for_the_reviewer(self):
        fill = {'action': 'fill', 'label': 'العميل', 'value': 'x'}
        self.assertIsNone(PolicyGate([], origin=LAB, write=True).check(fill))
        self.assertIsNotNone(PolicyGate([], origin=LAB, write=False).check(fill))
        gate = PolicyGate([], origin=LAB, write=False)
        self.assertIsNone(gate.check({'action': 'goto', 'path': '/normal/invoices'}))
        self.assertIsNotNone(gate.check({'action': 'goto', 'path': '//evil.example/'}))
        self.assertIsNotNone(gate.check({'action': 'login', 'user': 'demo', 'password': 'raqeeb-lab'}))  # never logged


if __name__ == '__main__':
    unittest.main()
