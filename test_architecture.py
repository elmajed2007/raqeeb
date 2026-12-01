"""0.10 architecture (ADR-004): mode registry, one verdict rule, BURHAN's read-only RPC channel, error records,
Ed25519 signatures. Fast: no browser."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import hashlib, hmac, json, os, subprocess, sys, tempfile, threading, unittest, uuid
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

TMP = Path(tempfile.mkdtemp())
os.environ['RAQEEB_REPORTS'] = str(TMP / 'reports')
import lab, modes, run, signing  # noqa: E402
from gate import PolicyGate  # noqa: E402
from odoo_rpc import Channel, check_spec  # noqa: E402
from verdict import field_status  # noqa: E402

HERE = Path(__file__).resolve().parent
PNG = b'\x89PNG\r\n\x1a\nraqeeb-arch'


class Quiet(WSGIRequestHandler):
    def log_message(self, *a):
        pass


class Registry(unittest.TestCase):
    def test_every_url_mode_has_one_owner(self):
        self.assertEqual(set(modes.BY_NAME), {'normal', 'fault', 'url', 'platform'})
        for m in modes.REGISTRY.values():
            for attr in ('prepare', 'run', 'validate', 'judge'):
                self.assertTrue(callable(getattr(m, attr)), (m.type, attr))

    def test_reports_without_a_type_are_the_fixture(self):  # reports up to 0.9
        self.assertIs(modes.for_report({}), modes.REGISTRY['fixture'])
        with self.assertRaises(ValueError):
            modes.for_report({'type': 'other'})


class VerdictRule(unittest.TestCase):
    def test_rule(self):
        self.assertEqual(field_status(False, False, False, False), 'review')
        self.assertEqual(field_status(True, True, True, True), 'pass')
        self.assertEqual(field_status(True, True, False, False), 'fail')
        self.assertEqual(field_status(True, False, False, False), 'review')  # same channel: disagreement is never a verdict
        self.assertEqual(field_status(True, False, False, False, independent=True), 'fail')
        self.assertEqual(field_status(True, False, True, False, independent=True), 'review')
        self.assertEqual(field_status(True, False, False, True, independent=True), 'review')


class RpcGate(unittest.TestCase):
    def test_read_only_and_only_on_a_target(self):
        g = PolicyGate([], origin='http://127.0.0.1:9', write=True)
        self.assertIsNone(g.check({'action': 'rpc', 'model': 'account.move', 'method': 'search_read'}))
        for method in ('write', 'create', 'unlink', 'execute', 'action_post', 'read_group'):
            self.assertIsNotNone(g.check({'action': 'rpc', 'model': 'account.move', 'method': method}), method)
        self.assertIsNotNone(g.check({'action': 'rpc', 'model': 'res.users; drop', 'method': 'search_count'}))
        self.assertIsNotNone(PolicyGate([]).check({'action': 'rpc', 'model': 'x', 'method': 'search_count'}))

    def test_platform_file_reads_are_checked(self):
        check_spec({'op': 'count', 'model': 'account.move', 'domain': [['state', '=', 'posted']]}, 'ok')
        check_spec({'op': 'sum', 'model': 'account.move', 'field': 'amount_total'}, 'ok')
        for bad in ({'op': 'write', 'model': 'x'}, {'op': 'count', 'model': 'x', 'field': 'y'}, {'op': 'value', 'model': 'x'},
                    {'op': 'count', 'model': 'x', 'domain': [['a', 'exec', 1]]}, {'op': 'count', 'model': 'x', 'domain': ['|']},
                    {'op': 'count', 'model': 'x', 'method': 'write'}):
            with self.assertRaises(ValueError, msg=bad):
                check_spec(bad, 'bad')


class LabRpc(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server('127.0.0.1', 0, lab.app, handler_class=Quiet)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.origin = f'http://127.0.0.1:{cls.server.server_port}'
        with lab.LOCK:
            lab.STORE['fault'] += [{'id': next(lab.IDS), 'customer': 'rpc-t', 'qty': 3.0, 'unit': 120.0, 'total': 120.0},
                                   {'id': next(lab.IDS), 'customer': 'rpc-t', 'qty': 2.0, 'unit': 50.0, 'total': 50.0}]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_channel_reads_stored_data_through_the_gate(self):
        ledger = []
        ch = Channel(self.origin, 'fault', 'demo', 'raqeeb-lab', PolicyGate(ledger, origin=self.origin, write=False))
        ch.login()
        dom = [['customer', '=', 'rpc-{run}']]
        self.assertEqual(ch.read('c', {'op': 'count', 'model': 'lab.invoice', 'domain': dom}, 't'), '2')
        self.assertEqual(ch.read('c', {'op': 'sum', 'model': 'lab.invoice', 'domain': dom, 'field': 'total'}, 't'), '170')
        self.assertEqual(ch.read('c', {'op': 'value', 'model': 'lab.invoice', 'domain': dom, 'field': 'qty'}, 't'), '3')
        self.assertIsNone(ch.read('c', {'op': 'value', 'model': 'lab.invoice', 'domain': [['customer', '=', 'none']],
                                        'field': 'total'}, 't'))
        ch.close()
        self.assertEqual([e['step']['action'] for e in ledger], ['login', 'rpc', 'rpc', 'rpc', 'rpc'])
        self.assertNotIn('raqeeb-lab', json.dumps(ledger))

    def test_wrong_password_and_writes_are_refused_by_the_platform_too(self):
        import xmlrpc.client
        from settings import ConfigError
        with self.assertRaises(ConfigError):
            Channel(self.origin, 'fault', 'demo', 'nope', PolicyGate([], origin=self.origin)).login()
        obj = xmlrpc.client.ServerProxy(self.origin + '/xmlrpc/2/object')
        with self.assertRaises(xmlrpc.client.Fault):
            obj.execute_kw('fault', lab.UID, 'raqeeb-lab', 'lab.invoice', 'unlink', [[1]])


class PlatformJudge(unittest.TestCase):
    def case(self, folder, ex, rv, channel):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'c.png').write_bytes(PNG)
        c = {'id': 'c', 'label': 'l', 'examiner': {'sum': ex}, 'reviewer': {'sum': rv}, 'expected': {'sum': '460'},
             'names': {'sum': 'مجموع'}, 'evidence': 'c.png', 'sha256': hashlib.sha256(PNG).hexdigest()}
        if channel:
            c['channels'] = {'sum': channel}
        return c

    def test_page_and_stored_data_both_wrong_is_a_defect(self):
        from platform_audit import judge, validate
        f = TMP / 'pj'
        for ex, rv, ch, want in (('120', '170', 'odoo-rpc', 'fail'), ('460', '170', 'odoo-rpc', 'review'),
                                 ('120', '170', 'ui', 'review'), ('120', '170', None, 'review'), ('460', '460', 'odoo-rpc', 'pass')):
            c = self.case(f, ex, rv, ch)
            validate([c])  # 0.9 reports (no channels) still validate
            self.assertEqual(judge([c], f)[0]['status'], want, (ex, rv, ch))
        bad = self.case(f, '1', '1', 'ftp')
        with self.assertRaises(ValueError):
            validate([bad])


class Signatures(unittest.TestCase):
    def body(self, name):
        folder = TMP / 'reports' / name
        folder.mkdir(parents=True, exist_ok=True)
        from fixture import CASE_IDS, judge, oracle
        exp, cases = oracle(), []
        for cid in CASE_IDS:
            (folder / f'{cid}.png').write_bytes(PNG)
            cases.append({'id': cid, 'label': cid, 'examiner': dict(exp[cid]), 'reviewer': dict(exp[cid]),
                          'evidence': f'{cid}.png', 'sha256': hashlib.sha256(PNG).hexdigest()})
        return folder, {'run': name, 'version': 't', 'cases': cases, 'review': judge(cases, folder)}

    def test_ed25519_verifies_with_the_public_key_only(self):
        folder, body = self.body('a' * 32)
        doc = signing.sign(body, folder.parent)
        (folder / 'report.json').write_text(json.dumps(doc, ensure_ascii=False))
        pub = signing.public_key(folder.parent)
        self.assertEqual(doc['integrity']['alg'], 'Ed25519')
        self.assertEqual(doc['integrity']['key'], pub)
        self.assertEqual(modes.load_verified(folder / 'report.json', trusted_key=pub)[1][0]['status'], 'pass')
        other = '11' * 32
        with self.assertRaises(signing.IntegrityError):
            modes.load_verified(folder / 'report.json', trusted_key=other)
        doc['cases'][0]['examiner']['names'] = ['x']
        (folder / 'report.json').write_text(json.dumps(doc, ensure_ascii=False))
        with self.assertRaises(signing.IntegrityError):
            modes.load_verified(folder / 'report.json')
        self.assertEqual(oct((folder.parent / '.sign_key').stat().st_mode & 0o777), '0o600')

    def test_reports_signed_before_0_10_still_verify(self):
        folder, body = self.body('b' * 32)
        key = os.urandom(32)
        (folder.parent / '.hmac_key').write_text(key.hex())
        mac = hmac.new(key, signing._canonical(body), hashlib.sha256).hexdigest()
        (folder / 'report.json').write_text(json.dumps({**body, 'integrity': {'alg': 'HMAC-SHA256', 'mac': mac}}))
        self.assertEqual(modes.load_verified(folder / 'report.json')[1][0]['status'], 'pass')

    def test_third_party_cli(self):
        folder, body = self.body('c' * 32)
        (folder / 'report.json').write_text(json.dumps(signing.sign(body, folder.parent), ensure_ascii=False))
        pub = signing.public_key(folder.parent)
        env = dict(os.environ)
        ok = subprocess.run([sys.executable, 'signing.py', 'verify', str(folder / 'report.json'), '--key', pub],
                            capture_output=True, text=True, cwd=HERE, env=env)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertIn('VERIFIED', ok.stdout)
        bad = subprocess.run([sys.executable, 'signing.py', 'verify', str(folder / 'report.json'), '--key', '22' * 32],
                             capture_output=True, text=True, cwd=HERE, env=env)
        self.assertEqual(bad.returncode, 1)
        self.assertIn('NOT VERIFIED', bad.stdout)

    def test_third_party_never_accepts_an_hmac_report(self):  # verifier P1: a forger can ship his own .hmac_key
        folder, body = self.body('9' * 32)
        key = os.urandom(32)
        (folder.parent / '.hmac_key').write_text(key.hex())
        mac = hmac.new(key, signing._canonical(body), hashlib.sha256).hexdigest()
        (folder / 'report.json').write_text(json.dumps({**body, 'integrity': {'alg': 'HMAC-SHA256', 'mac': mac}}))
        r = subprocess.run([sys.executable, 'signing.py', 'verify', str(folder / 'report.json'), '--key', '33' * 32],
                           capture_output=True, text=True, cwd=HERE, env=dict(os.environ))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('NOT VERIFIED', r.stdout)
        with self.assertRaises(signing.IntegrityError):
            modes.load_verified(folder / 'report.json', trusted_key='33' * 32)

    def test_cli_exit_codes(self):
        folder, body = self.body('8' * 32)
        (folder / 'report.json').write_text(json.dumps(signing.sign(body, folder.parent), ensure_ascii=False))
        pub = signing.public_key(folder.parent)
        cli = lambda *a: subprocess.run([sys.executable, 'signing.py', 'verify', *a], capture_output=True, text=True,
                                        cwd=HERE, env=dict(os.environ))
        self.assertEqual(cli(str(folder / 'report.json'), '--key', 'not-hex').returncode, 2)
        (folder / 'sum.png').write_bytes(PNG + b'changed')
        r = cli(str(folder / 'report.json'), '--key', pub)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn('EVIDENCE CHANGED', r.stdout)
        stopped = signing.sign({'run': '8' * 32, 'status': 'error', 'message': 'x'}, folder.parent)
        (folder / 'error.json').write_text(json.dumps(stopped))
        r = cli(str(folder / 'error.json'), '--key', pub)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('stopped', r.stdout)

    def test_first_key_is_created_once_under_concurrency(self):
        d = TMP / 'race'
        keys, threads = [], [threading.Thread(target=lambda: keys.append(signing.public_key(d))) for _ in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(set(keys)), 1)
        self.assertEqual([p.name for p in d.iterdir()], ['.sign_key'])


class StoppedRuns(unittest.TestCase):
    def setUp(self):  # run.py may have been imported by another test module first: give this class its own folder
        self._reports, run.REPORTS = run.REPORTS, Path(tempfile.mkdtemp()) / 'reports'

    def tearDown(self):
        run.REPORTS = self._reports

    def test_a_stopped_run_leaves_a_signed_record_without_secrets(self):
        class Boom:
            type, names = 'platform', ('platform',)

            def run(self, ctx, args):
                ctx.secrets.append('s3cr3t-pass')
                ctx.emit('examiner', 'بدأ')
                raise TimeoutError('Timeout 15000ms exceeded while typing s3cr3t-pass\ncall log: ...')

        rid = uuid.uuid4().hex
        run.RUNS[rid] = {'state': 'running', 'events': []}
        try:
            run.execute(rid, Boom(), {})
            view = run.RUNS[rid]
            self.assertEqual(view['state'], 'error')
            msg = view['events'][-1]['label']
            self.assertIn('TimeoutError', msg)
            self.assertIn('Timeout 15000ms', msg)  # the first line helps the user act
            self.assertNotIn('s3cr3t-pass', json.dumps(view, ensure_ascii=False))
            path = run.REPORTS / rid / 'error.json'
            text = path.read_text(encoding='utf-8')
            self.assertNotIn('s3cr3t-pass', text)
            doc = json.loads(text)
            self.assertEqual((doc['status'], doc['type']), ('error', 'platform'))
            signing.verify(doc, path.parent.parent)  # signed like a report
        finally:
            run.RUNS.pop(rid, None)

    def stop_with(self, error, secrets=()):
        class Boom:
            type, names = 'site', ('url',)

            def run(self, ctx, args):
                ctx.secrets.extend(secrets)
                raise error
        rid = uuid.uuid4().hex
        run.RUNS[rid] = {'state': 'running', 'events': []}
        try:
            run.execute(rid, Boom(), {})
            return run.RUNS[rid]['events'][-1]['label'], (run.REPORTS / rid / 'error.json').read_text(encoding='utf-8')
        finally:
            run.RUNS.pop(rid, None)

    def test_tokens_in_urls_never_reach_the_record(self):  # verifier P2
        msg, text = self.stop_with(RuntimeError('Page.goto: net::ERR_UNSAFE_PORT at http://127.0.0.1:1/p?access_token=SECRETQ#frag'))
        self.assertIn('http://127.0.0.1:1/p', msg)
        for out in (msg, text):
            self.assertNotIn('SECRETQ', out)
            self.assertNotIn('frag', out)

    def test_a_short_password_drops_the_error_detail(self):
        msg, text = self.stop_with(RuntimeError('typed xy7 into the field'), secrets=['xy7'])
        self.assertNotIn('xy7', msg + text)
        self.assertIn('RuntimeError', msg)


class Requests(unittest.TestCase):
    def call(self, query, body):
        import io
        data = json.dumps(body).encode()
        env = {'REQUEST_METHOD': 'POST', 'PATH_INFO': '/api/run', 'QUERY_STRING': query, 'HTTP_HOST': '127.0.0.1:9',
               'HTTP_ORIGIN': 'http://127.0.0.1:9', 'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(data)),
               'wsgi.input': io.BytesIO(data)}
        out = {}
        saved, run.ORIGIN = run.ORIGIN, 'http://127.0.0.1:9'
        try:
            run.serve(env, lambda status, headers: out.update(status=status))
        finally:
            run.ORIGIN = saved
        return int(out['status'][:3])

    def test_malformed_platform_request_is_a_400_not_a_crash(self):
        for body in ({'platform': ['x']}, {'platform': {'a': 1}}, {'platform': 5}):
            self.assertEqual(self.call('mode=platform', body), 400, body)


class Amounts(unittest.TestCase):  # verifier P2: decimals and currency marks
    def test_platform_amounts(self):
        from verdict import same
        for a, b in (('1,234.50', '1234.5'), ('١٬٢٣٤٫٥', '1234.5'), ('1234.5 ر.س', '1234.50'), ('SAR 1,200.00', '1200')):
            self.assertTrue(same(a, b), (a, b))
        for a, b in (('3 6 0', '360'), ('36,0', '360'), ('0360', '360'), ('120', '170')):
            self.assertFalse(same(a, b), (a, b))


if __name__ == '__main__':
    unittest.main()
