"""Fast tests (no browser): HTTP boundaries, terminal states, oracle, gate, verdict, signatures, CLI refusals."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import copy, hashlib, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ['RAQEEB_REPORTS'] = str(TMP / 'reports')
os.environ.pop('RAQEEB_HMAC_KEY', None)
import fixture, run  # noqa: E402
from fixture import CASE_IDS, judge, oracle, validate as validate_cases  # noqa: E402
from gate import PolicyGate  # noqa: E402
from modes import load_verified  # noqa: E402
from signing import IntegrityError, sign  # noqa: E402
from verdict import normalize_number, now, overall  # noqa: E402
from model_review import parse_answer  # noqa: E402

PNG = b'\x89PNG\r\n\x1a\nraqeeb-test'


def call(method, path, host='127.0.0.1:9', origin=None, query=''):
    env = {'REQUEST_METHOD': method, 'PATH_INFO': path, 'QUERY_STRING': query, 'HTTP_HOST': host}
    if origin:
        env['HTTP_ORIGIN'] = origin
    seen = {}
    body = b''.join(run.serve(env, lambda s, h: seen.update(status=s)))
    return int(seen['status'][:3]), body.decode('utf-8', 'replace')


def make_cases(folder, observed=None):
    folder.mkdir(parents=True, exist_ok=True)
    exp, cases = oracle(), []
    for cid in CASE_IDS:
        (folder / (cid + '.png')).write_bytes(PNG + cid.encode())
        obs = copy.deepcopy((observed or exp)[cid])
        cases.append({'id': cid, 'label': cid, 'examiner': obs, 'reviewer': copy.deepcopy(obs),
                      'evidence': cid + '.png', 'sha256': hashlib.sha256(PNG + cid.encode()).hexdigest()})
    return cases


class HTTPBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run.ORIGIN = 'http://127.0.0.1:9'

    def test_host_guard_is_arabic_and_links_home(self):
        code, body = call('GET', '/', host='localhost:9')
        self.assertEqual(code, 400)
        self.assertIn('افتح رقيب', body)
        self.assertIn('http://127.0.0.1:9/', body)

    def test_origin_required(self):
        self.assertEqual(call('POST', '/api/run', query='mode=normal')[0], 403)
        self.assertEqual(call('POST', '/api/run', origin='http://evil', query='mode=normal')[0], 403)

    def test_mode_must_be_single_and_known(self):
        o = run.ORIGIN
        for q in ('mode=x', 'mode=normal&a=1', 'mode=normal&mode=fault', 'mode=', ''):
            self.assertEqual(call('POST', '/api/run', origin=o, query=q)[0], 400, q)

    def test_conflict_while_running(self):
        run.RUNS['f' * 32] = {'state': 'running', 'events': []}
        try:
            self.assertEqual(call('POST', '/api/run', origin=run.ORIGIN, query='mode=normal')[0], 409)
        finally:
            run.RUNS.pop('f' * 32)

    def test_paths_cannot_escape(self):
        rid = 'a' * 32
        for p in ('/api/run/../run.py', f'/api/run/{rid}/../../run.py', f'/api/run/{rid}/run.py', '/run.py',
                  '/raq/app.js', f'/api/run/{rid}/.hmac_key', f'/api/run/{rid}/.sign_key', '/api/run/' + 'G' * 32):
            self.assertEqual(call('GET', p)[0], 404, p)


class TerminalStates(unittest.TestCase):
    def test_folder_failure_ends_in_error_not_running(self):  # A1-001 / E7
        blocker = TMP / 'not-a-dir'
        blocker.write_text('x')
        saved, run.REPORTS = run.REPORTS, blocker
        rid = 'b' * 32
        run.RUNS[rid] = {'state': 'running', 'events': []}
        try:
            run.execute(rid, run.BY_NAME['normal'], {'scenario': 'normal'})
            self.assertEqual(run.RUNS[rid]['state'], 'error')
            self.assertFalse(any(r['state'] == 'running' for r in run.RUNS.values()))
        finally:
            run.REPORTS = saved
            run.RUNS.pop(rid, None)


class OracleAndNormalization(unittest.TestCase):
    def test_oracle_from_rules(self):
        e = oracle()
        self.assertEqual(e['sum'], {'names': ['مبنى تجريبي', 'مستودع تجريبي'], 'count': '2', 'total': '360'})
        self.assertEqual(e['empty'], {'validation': fixture.MSG_NAME, 'count': '2'})
        self.assertEqual(e['invalid_value'], {'validation': fixture.MSG_VALUE, 'count': '2'})
        self.assertEqual(e['reload']['total'], '360')

    def test_digits(self):  # A3-001
        for raw, want in (('٣٦٠', '360'), ('۳۶۰', '360'), ('1,200', '1200'), ('١٬٢٠٠', '1200'), (' 360 ', '360'),
                          ('360.5', None), ('abc', None), (None, None),
                          ('3 6 0', None), ('36,0', None), ('0360', None), ('³⁶⁰', None), ('1,2000', None),
                          ('\u061c٣٦٠\u061c', '360'), ('\u2067360\u2069', '360'), ('0', '0')):
            self.assertEqual(normalize_number(raw), want, raw)


class Gate(unittest.TestCase):
    def test_denies_and_logs(self):
        ledger, gate = [], PolicyGate([])
        gate.ledger = ledger
        for step in ({'action': 'goto', 'url': 'https://evil'}, {'action': 'click', 'role': 'link', 'name': 'x'},
                     {'action': 'fill', 'label': 'x', 'value': 'y', 'extra': 1}, {'action': 'fill', 'label': 'x', 'value': 'y' * 201}):
            with self.assertRaises(PermissionError):
                gate.run('examiner', 'create', step, lambda s: self.fail('denied step executed'))
        self.assertEqual([e['decision'] for e in ledger], ['deny'] * 4)

    def test_allows_scenario_steps(self):
        ledger, gate, done = [], PolicyGate([]), []
        gate.ledger = ledger
        for c in fixture.SCENARIOS['cases']:
            for s in c['steps']:
                gate.run('reviewer', c['id'], s, done.append)
        self.assertTrue(all(e['decision'] == 'allow' and 'ms' in e for e in ledger))
        self.assertEqual(len(done), sum(len(c['steps']) for c in fixture.SCENARIOS['cases']))


class Verdict(unittest.TestCase):
    def test_pass_fail_review_and_precedence(self):  # A5-001 / E6
        folder = TMP / 'v1'
        cases = make_cases(folder)
        self.assertEqual(overall(judge(cases, folder))[0], 'pass')
        bad = copy.deepcopy(cases)
        for side in ('examiner', 'reviewer'):
            bad[1][side]['total'] = '240'
        self.assertEqual([r['status'] for r in judge(bad, folder)][1], 'fail')
        split = copy.deepcopy(cases)
        split[0]['reviewer']['count'] = '5'
        self.assertEqual(judge(split, folder)[0]['status'], 'review')
        both = copy.deepcopy(bad)
        both[0]['sha256'] = '0' * 64
        self.assertEqual(overall(judge(both, folder)), ('review', 'يحتاج مراجعة'))

    def test_arabic_digits_pass(self):
        folder = TMP / 'v2'
        cases = make_cases(folder)
        for side in ('examiner', 'reviewer'):
            cases[1][side]['total'] = '٣٦٠'
        self.assertEqual(judge(cases, folder)[1]['status'], 'pass')

    def test_schema_refusals(self):  # A1-002 / A1-003
        folder = TMP / 'v3'
        cases = make_cases(folder)
        for mutate in (lambda c: c[0].pop('sha256'), lambda c: c[1].update(evidence='create.png'),
                       lambda c: c.pop(), lambda c: c[0]['examiner'].pop('count')):
            broken = copy.deepcopy(cases)
            mutate(broken)
            with self.assertRaises(ValueError):
                validate_cases(broken)


class Signatures(unittest.TestCase):  # A6-001 / E2 / E3
    def write(self, name, cases):
        folder = Path(os.environ['RAQEEB_REPORTS']) / name
        body = {'run': name, 'cases': cases, 'review': judge(cases, folder), 'events': [{'at': now()}]}
        (folder / 'report.json').write_text(json.dumps(sign(body, folder.parent), ensure_ascii=False), encoding='utf-8')
        return folder / 'report.json'

    def test_untouched_verifies(self):
        name = 'c' * 32
        path = self.write(name, make_cases(Path(os.environ['RAQEEB_REPORTS']) / name))
        self.assertEqual(overall(load_verified(path)[1])[0], 'pass')

    def test_edited_observation_is_refused(self):
        name = 'd' * 32
        folder = Path(os.environ['RAQEEB_REPORTS']) / name
        exp = oracle()
        exp_bad = copy.deepcopy(exp)
        exp_bad['sum']['total'] = '240'
        path = self.write(name, make_cases(folder, exp_bad))
        doc = json.loads(path.read_text())
        for side in ('examiner', 'reviewer'):
            doc['cases'][1][side]['total'] = '360'
        path.write_text(json.dumps(doc, ensure_ascii=False))
        with self.assertRaises(IntegrityError):
            load_verified(path)

    def test_swapped_image_with_new_hash_is_refused(self):
        name = 'e' * 32
        folder = Path(os.environ['RAQEEB_REPORTS']) / name
        path = self.write(name, make_cases(folder))
        (folder / 'sum.png').write_bytes(PNG + b'forged')
        self.assertEqual(load_verified(path)[1][1]['status'], 'review')  # hash no longer matches
        doc = json.loads(path.read_text())
        doc['cases'][1]['sha256'] = hashlib.sha256(PNG + b'forged').hexdigest()
        path.write_text(json.dumps(doc, ensure_ascii=False))
        with self.assertRaises(IntegrityError):
            load_verified(path)

    def test_cli_refuses_tampered_report_with_exit_4(self):
        name = 'f' * 31 + '0'
        folder = Path(os.environ['RAQEEB_REPORTS']) / name
        path = self.write(name, make_cases(folder))
        doc = json.loads(path.read_text())
        del doc['cases'][0]['sha256']
        path.write_text(json.dumps(doc, ensure_ascii=False))
        r = subprocess.run([sys.executable, 'model_review.py', str(path)], capture_output=True, text=True,
                           cwd=Path(__file__).parent, env=dict(os.environ))
        self.assertEqual(r.returncode, 4)
        self.assertIn('Report refused', r.stderr)
        self.assertNotIn('Traceback', r.stderr)


class KeyHandling(unittest.TestCase):
    def test_verifying_never_creates_a_key(self):
        folder = TMP / 'nokey' / 'r'
        folder.mkdir(parents=True)
        (folder / 'report.json').write_text(json.dumps({'cases': [], 'integrity': {'alg': 'HMAC-SHA256', 'mac': 'x'}}))
        with self.assertRaises(IntegrityError):
            load_verified(folder / 'report.json')
        self.assertFalse((TMP / 'nokey' / '.hmac_key').exists())
        (folder / 'report.json').write_text(json.dumps({'cases': [], 'integrity': {'alg': 'Ed25519', 'key': '00' * 32, 'sig': '00'}}))
        with self.assertRaises(IntegrityError):
            load_verified(folder / 'report.json')
        self.assertFalse((TMP / 'nokey' / '.sign_key').exists())


class ParseAnswer(unittest.TestCase):  # A1-004
    def test_fences(self):
        body = json.dumps({'cases': [{'id': k, 'verdict': 'pass'} for k in CASE_IDS]})
        for wrapped in (body, '```json\n' + body + '\n```', '```\n' + body + '\n```', '```JSON ' + body + '```'):
            self.assertEqual(set(parse_answer(wrapped)), set(CASE_IDS))
        with self.assertRaises(ValueError):
            parse_answer('{"cases":[]}')


if __name__ == '__main__':
    unittest.main()
