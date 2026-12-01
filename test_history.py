"""0.12 reports dashboard: every run on disk listed from its verified, re-judged report; stopped and tampered runs
named for what they are; CSV export safe in spreadsheets. No browser."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import hashlib, io, json, os, tempfile, unittest, uuid
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ['RAQEEB_REPORTS'] = str(TMP / 'reports')
import history, run, signing  # noqa: E402
from fixture import CASE_IDS, judge, oracle  # noqa: E402

PNG = b'\x89PNG\r\n\x1a\nraqeeb-history'


def write_run(reports, mode='normal', started='2026-12-01T10:00:00.000+00:00', wrong_total=False):
    rid = uuid.uuid4().hex
    folder = reports / rid
    folder.mkdir(parents=True)
    exp, cases = oracle(), []
    for cid in CASE_IDS:
        (folder / f'{cid}.png').write_bytes(PNG)
        seen = dict(exp[cid])
        if wrong_total and cid == 'sum':
            seen['total'] = '240'
        cases.append({'id': cid, 'label': cid, 'examiner': dict(seen), 'reviewer': dict(seen), 'evidence': f'{cid}.png',
                      'sha256': hashlib.sha256(PNG).hexdigest()})
    body = {'version': 't', 'run': rid, 'mode': mode, 'type': 'fixture', 'status': 'pass', 'started_at': started,
            'finished_at': started.replace('10:00:00', '10:00:07'), 'cases': cases, 'review': judge(cases, folder),
            'events': [], 'ledger': [{'actor': 'examiner', 'decision': 'deny', 'reason': 'x', 'step': {'action': 'goto'}}]}
    (folder / 'report.json').write_text(json.dumps(signing.sign(body, reports), ensure_ascii=False))
    return rid


def call(path):
    env = {'REQUEST_METHOD': 'GET', 'PATH_INFO': path.split('?')[0], 'QUERY_STRING': '', 'HTTP_HOST': '127.0.0.1:9',
           'wsgi.input': io.BytesIO(b'')}
    out = {}
    saved, run.ORIGIN = run.ORIGIN, 'http://127.0.0.1:9'
    try:
        body = b''.join(run.serve(env, lambda status, headers: out.update(status=status, headers=dict(headers))))
    finally:
        run.ORIGIN = saved
    return int(out['status'][:3]), out['headers'], body


class History(unittest.TestCase):
    def setUp(self):
        self._reports = run.REPORTS
        run.REPORTS = self.reports = Path(tempfile.mkdtemp()) / 'reports'
        self.reports.mkdir()

    def tearDown(self):
        run.REPORTS = self._reports

    def test_every_run_with_its_rejudged_verdict(self):
        ok = write_run(self.reports, started='2026-11-30T09:00:00.000+00:00')
        bad = write_run(self.reports, 'fault', wrong_total=True)
        items = history.runs(self.reports)
        self.assertEqual([i['id'] for i in items], [bad, ok])  # newest first
        b = items[0]
        self.assertEqual((b['status'], b['failed'], b['defects'], b['denied'], b['seconds'], b['signature']),
                         ('fail', 1, 1, 1, 7.0, 'Ed25519'))
        self.assertEqual(b['name'], 'المثال المدمج · حالة الخلل')
        self.assertEqual(items[1]['status'], 'pass')

    def test_a_changed_report_is_never_listed_with_its_verdict(self):
        rid = write_run(self.reports)
        f = self.reports / rid / 'report.json'
        doc = json.loads(f.read_text())
        doc['status'] = 'pass'
        doc['cases'][1]['examiner']['total'] = '999'
        f.write_text(json.dumps(doc))
        item = history.runs(self.reports)[0]
        self.assertEqual(item['status'], 'tampered')
        self.assertNotIn('cases', item)
        self.assertEqual(history.detail(self.reports, rid), {'summary': item})

    def test_evidence_replaced_after_the_run_makes_it_review(self):
        rid = write_run(self.reports)
        self.assertEqual(history.runs(self.reports)[0]['status'], 'pass')  # cached now
        (self.reports / rid / 'sum.png').write_bytes(PNG + b'x')
        item = history.runs(self.reports)[0]  # the cache follows every file of the run
        self.assertEqual((item['status'], item['evidence_ok']), ('review', False))

    def test_stopped_runs_are_listed_with_their_reason(self):
        class Boom:
            type, names = 'platform', ('platform',)

            def run(self, ctx, args):
                raise RuntimeError('cannot sign in')
        rid = uuid.uuid4().hex
        run.RUNS[rid] = {'state': 'running', 'events': [], 'target': 'http://127.0.0.1:8766'}
        try:
            run.execute(rid, Boom(), {})
        finally:
            run.RUNS.pop(rid, None)
        item = history.runs(self.reports)[0]
        self.assertEqual((item['status'], item['name'], item['type']), ('error', 'http://127.0.0.1:8766', 'platform'))
        self.assertIn('cannot sign in', item['message'])
        self.assertIn('events', history.detail(self.reports, rid))

    def test_api_and_pages(self):
        rid = write_run(self.reports, wrong_total=True)
        code, _, body = call('/api/runs')
        x = json.loads(body)
        self.assertEqual((code, x['runs'][0]['id'], x['running']), (200, rid, False))
        code, _, body = call(f'/api/run/{rid}/detail')
        d = json.loads(body)
        self.assertEqual((code, d['summary']['status'], len(d['review'])), (200, 'fail', len(CASE_IDS)))
        self.assertTrue(all('case_label' in r and 'status_label' in r for r in d['review']))
        self.assertEqual(call('/api/run/' + 'f' * 32 + '/detail')[0], 404)
        self.assertEqual(call('/api/run/../x/detail')[0], 404)
        for page in ('/dashboard', '/report', '/dashboard.js', '/report.js'):
            code, headers, _ = call(page)
            self.assertEqual(code, 200, page)
            self.assertIn("script-src 'self'", headers['Content-Security-Policy'])

    def test_csv_opens_in_a_spreadsheet_without_running_formulas(self):
        write_run(self.reports)
        items = history.runs(self.reports)
        items[0]['name'] = '=HYPERLINK("http://evil")'
        text = history.to_csv(items)
        self.assertTrue(text.startswith('﻿'))
        self.assertIn("'=HYPERLINK", text)
        code, headers, body = call('/api/runs.csv')
        self.assertEqual(code, 200)
        self.assertIn('attachment', headers['Content-Disposition'])
        self.assertEqual(body.decode('utf-8-sig').splitlines()[0].split(',')[0], 'run')


if __name__ == '__main__':
    unittest.main()
