"""Mutation suite (A4-001, verifier mutants M7-M9): inject real defects into a copy of the fixture; every one must be caught,
and a correct total in Arabic-Indic digits must still pass."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import http.client, json, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
J = "key.endsWith('fault')&&i===1?0:row.value"
T = "$('#total').textContent=rows.reduce"
MUTANTS = {  # name: (patches, expected overall status)
    'M0_baseline': ([], 'pass'),
    'M1_second_name_blank': ([("e.textContent=row.name", "e.textContent=i?'':row.name")], 'fail'),
    'M2_accepts_zero_value': ([("value<1", "value<0")], 'fail'),
    'M3_empty_name_still_adds': ([("if(!name){$('#error').textContent='اسم المشروع مطلوب';return;}",
                                   "if(!name){$('#error').textContent='اسم المشروع مطلوب';rows.push({name:'',value:0});sessionStorage.setItem(key,JSON.stringify(rows));render();return;}")], 'fail'),
    'M4_no_persistence': ([("sessionStorage.getItem(key)", "null")], 'fail'),
    'M5_arabic_digits_total': ([("$('#total').textContent=rows.reduce", "$('#total').textContent=(x=>x.toLocaleString('ar-SA'))(rows.reduce"),
                                (J + "),0);", J + "),0));")], 'pass'),
    'M7_total_spaced_digits': ([(T, "$('#total').textContent=(x=>String(x).split('').join(' '))(rows.reduce"),
                                (J + "),0);", J + "),0));")], 'fail'),
    'M8_total_bad_grouping': ([(T, "$('#total').textContent=(x=>{const t=String(x);return t.length>2?t.slice(0,2)+','+t.slice(2):t;})(rows.reduce"),
                               (J + "),0);", J + "),0));")], 'fail'),
    'M9_total_bidi_wrapped': ([(T, "$('#total').textContent=(x=>'\\u2067'+x+'\\u2069')(rows.reduce"),
                               (J + "),0);", J + "),0));")], 'pass'),
    'M6_count_wrong_live': ([("$('#count').textContent=rows.length", "$('#count').textContent=rows.length+(rows.length===1?5:0)")], 'fail'),
}


def copy_app(project):
    """Only what a run needs (code, scenarios, raq/): never .venv, reports or anything else in the project folder,
    which can be gigabytes (a .venv with PySide6 is ~1 GB, and this runs once per mutant)."""
    project.mkdir(parents=True)
    for f in HERE.glob('*.py'):
        shutil.copy2(f, project / f.name)
    shutil.copy2(HERE / 'scenarios.json', project / 'scenarios.json')
    shutil.copytree(HERE / 'raq', project / 'raq')


def run_once(project, port):
    env = dict(os.environ, RAQEEB_REPORTS=str(project / 'reports'), RAQEEB_CONFIG_DIR=str(project / 'config'))
    p = subprocess.Popen([sys.executable, 'run.py', '--port', str(port)], cwd=project, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(80):
            try:
                c = http.client.HTTPConnection('127.0.0.1', port, timeout=1)
                c.request('POST', '/api/run?mode=normal', headers={'Origin': f'http://127.0.0.1:{port}'})
                r = c.getresponse()
                break
            except OSError:
                time.sleep(.1)
        rid = json.loads(r.read())['id']
        for _ in range(200):
            c = http.client.HTTPConnection('127.0.0.1', port)
            c.request('GET', '/api/run/' + rid)
            view = json.loads(c.getresponse().read())
            if view['state'] != 'running':
                return view
            time.sleep(.3)
        raise AssertionError('run did not finish')
    finally:
        p.terminate()
        p.wait(timeout=10)


class Mutations(unittest.TestCase):
    def test_every_mutant(self):
        base, port, summary = Path(tempfile.mkdtemp()), 18930, {}
        for name, (patches, want) in MUTANTS.items():
            with self.subTest(name):
                project = base / name
                copy_app(project)
                fx = project / 'raq' / 'fixture.js'
                src = fx.read_text(encoding='utf-8')
                for a, b in patches:
                    self.assertIn(a, src, name)
                    src = src.replace(a, b)
                fx.write_text(src, encoding='utf-8')
                port += 1
                view = run_once(project, port)
                self.assertEqual(view['state'], 'done', view['events'][-2:])
                summary[name] = (view['result']['status'], [(r['id'], r['status']) for r in view['result']['review'] if r['status'] != 'pass'])
                self.assertEqual(view['result']['status'], want, summary[name])
        shutil.rmtree(base, ignore_errors=True)
        print('\n' + json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    unittest.main()
