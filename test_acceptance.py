"""End-to-end through the dashboard (390px, RTL): both modes, signed report, evidence, timestamps, personas."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import os, re, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect

REPORTS = Path(tempfile.mkdtemp()) / 'reports'
os.environ['RAQEEB_REPORTS'] = str(REPORTS)
from fixture import CASE_IDS  # noqa: E402
from signing import load_verified  # noqa: E402
from verdict import overall  # noqa: E402
import settings  # noqa: E402

FAKE_KEY = 'sk-acceptance-' + 'Zz9' * 10  # saved in Settings; must never reach a report

EXPECTED = {'normal': ('pass', 'ناجح', set()), 'fault': ('fail', 'لا يطابق التوقعات', {'sum', 'reload'})}


class QA(unittest.TestCase):
    def test_dashboard(self):
        os.environ['RAQEEB_CONFIG_DIR'] = tempfile.mkdtemp()  # a clean Settings folder for this server
        settings.KeyStore().set('anthropic', FAKE_KEY)
        port = 18765
        base = f'http://127.0.0.1:{port}'
        p = subprocess.Popen([sys.executable, 'run.py', '--port', str(port)], cwd=Path(__file__).parent,
                             env=dict(os.environ, RAQEEB_REPORTS=str(REPORTS), RAQEEB_CONFIG_DIR=os.environ['RAQEEB_CONFIG_DIR']), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(80):
                try:
                    with urlopen(base, timeout=.25):
                        break
                except OSError:
                    time.sleep(.1)
            else:
                self.fail('server did not start')
            with sync_playwright() as w:
                b = w.chromium.launch(executable_path=os.environ.get('RAQEEB_CHROMIUM') or None)
                page = b.new_page(viewport={'width': 390, 'height': 844})
                page.goto(base)
                self.assertEqual(page.evaluate('[document.dir, document.documentElement.lang]'), ['rtl', 'ar'])
                self.assertEqual(page.locator('#timeline button').count(), 8)  # control room stages, real buttons
                sc = page.request.get(base + '/api/scenarios').json()
                self.assertEqual(tuple(c['id'] for c in sc['cases']), CASE_IDS)
                font = page.request.get(base + '/fonts/rajdhani-700.woff2')
                self.assertEqual((font.status, font.headers['content-type']), (200, 'font/woff2'))
                self.assertEqual(page.request.get(base + '/fonts/..%2Frun.py').status, 404)
                expect(page.locator('#botB svg[data-role=inspector]')).to_have_count(1)  # BASEER drawn under the CSP
                expect(page.locator('#botU svg[data-role=auditor]')).to_have_count(1)  # BURHAN
                for mode, (code, label, failing) in EXPECTED.items():
                    page.locator(f'[data-mode={mode}]').click()
                    expect(page.locator('#examiner')).to_have_attribute('aria-busy', 'true', timeout=8000)
                    expect(page.locator('#status')).to_have_text('اكتمل التشغيل', timeout=30000)
                    expect(page.locator('#verdict .chip')).to_have_class(re.compile(r'\b' + code + r'\b'))
                    expect(page.locator('#verdict')).to_contain_text(label)
                    self.assertEqual(page.locator('#cases > li').count(), len(CASE_IDS))
                    self.assertEqual(page.locator('#cases > li.fail').count(), len(failing))
                    self.assertTrue(re.match(r'^\d{1,2}:\d\d:\d\d', page.locator('#events li time').first.text_content()))
                    self.assertFalse(page.evaluate('document.documentElement.scrollWidth > innerWidth'))
                    download = page.locator('#download').get_attribute('href')
                    rid = download.split('/')[3]
                    self.assertNotIn(FAKE_KEY, (REPORTS / rid / 'report.json').read_text(encoding='utf-8'))
                    report, review = load_verified(REPORTS / rid / 'report.json')
                    self.assertEqual(overall(review)[0], code)
                    self.assertEqual({r['id'] for r in review if r['status'] == 'fail'}, failing)
                    self.assertTrue(report['started_at'] < report['finished_at'])
                    self.assertTrue(all(e['decision'] == 'allow' for e in report['ledger']))
                    self.assertEqual({e['actor'] for e in report['ledger']}, {'examiner', 'reviewer'})
                    for cid in CASE_IDS:
                        img = page.request.get(f'{base}/api/run/{rid}/{cid}.png')
                        self.assertEqual(img.status, 200)
                        self.assertTrue(img.body().startswith(b'\x89PNG'))
                    self.assertEqual(page.request.get(f'{base}/api/run/{rid}/.hmac_key').status, 404)
                    page.screenshot(path=REPORTS / rid / 'dashboard.png', full_page=True)
                b.close()
        finally:
            p.terminate()
            p.wait(timeout=10)


if __name__ == '__main__':
    unittest.main()
