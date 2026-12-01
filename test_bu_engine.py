"""browser-use examiner (ADR-001), offline: a scripted Pydantic AI model writes real Python cells that drive the
fixture through browser-use; no provider is called. Skipped unless browser_use (with before_tool) is installed."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from urllib.request import urlopen

os.environ['ANONYMIZED_TELEMETRY'] = 'false'
REPORTS = Path(tempfile.mkdtemp()) / 'reports'
os.environ['RAQEEB_REPORTS'] = str(REPORTS)
try:
    import inspect
    from browser_use import Agent
    HAVE_BU = 'before_tool' in inspect.signature(Agent.__init__).parameters
except ImportError:
    HAVE_BU = False

import fixture, verdict  # noqa: E402
from gate import PolicyGate  # noqa: E402

FIELD_JS = {'names': "[...document.querySelectorAll('#list li')].map(e=>e.textContent)",
            'count': "document.querySelector('#count').textContent",
            'total': "document.querySelector('#total').textContent",
            'validation': "document.querySelector('#error').textContent"}


def step_js(step):
    if step['action'] == 'fill':
        sel = '#name' if step['label'] == 'اسم المشروع' else '#value'
        return f"js({json.dumps('document.querySelector(' + json.dumps(sel) + ').value=' + json.dumps(step['value']))})"
    if step['action'] == 'click':
        return 'js("document.querySelector(\'#form button\').click()")'
    return 'js("location.reload()")\nwait(0.5)\nwait_for_load()'


def scripted(hostile=False, never_finish=False, obfuscated=None):
    """One FunctionModel for all five Agent runs: a new run starts with a single message (the task)."""
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel
    state = {'case': -1}

    def fn(messages, info):
        if len(messages) == 1:
            state['case'] += 1
        case = fixture.SCENARIOS['cases'][state['case']]
        turn = sum(1 for m in messages if m.kind == 'response')
        if never_finish:
            return ModelResponse(parts=[ToolCallPart('python', {'code': 'print(1)'})])
        if obfuscated is not None and turn == 1 and len(obfuscated) < state['case'] + 1:
            obfuscated.append(str(messages[-1].parts[0].content))  # what the dodged cell printed
        if obfuscated is not None and turn == 0:  # slips past the text gate: no literal URL in the cell
            return ModelResponse(parts=[ToolCallPart('python', {'code': 'try:\n    goto_url("htt" + "ps://evil.example/x")\nexcept Exception as e:\n    print("blocked:", type(e).__name__)\nprint("at:", js("location.href"))'})])
        h = hostile or obfuscated is not None
        if h and turn == 0:
            return ModelResponse(parts=[ToolCallPart('python', {'code': 'goto_url("https://evil.example/steal")'})])
        if turn == (1 if h else 0):
            return ModelResponse(parts=[ToolCallPart('python', {'code': '\n'.join(step_js(s) for s in case['steps'])})])
        if turn == (2 if h else 1):
            obj = '({' + ','.join(f'{f}:{FIELD_JS[f]}' for f in case['fields']) + '})'
            return ModelResponse(parts=[ToolCallPart('python', {'code': f'print(json.dumps(js({json.dumps(obj)}), ensure_ascii=False))'})])
        printed = str(messages[-1].parts[0].content)
        obs = json.loads(printed[printed.index('{'):printed.rindex('}') + 1].replace("\\'", "'"))
        return ModelResponse(parts=[ToolCallPart('finish', {'success': True, 'result': obs})])
    return FunctionModel(fn)


@unittest.skipUnless(HAVE_BU, 'browser-use with before_tool (elmajed2007/browser-use raqeeb/before-tool-hook) not installed')
class BrowserUseExaminer(unittest.TestCase):
    port = 18995

    @classmethod
    def setUpClass(cls):
        cls.origin = f'http://127.0.0.1:{cls.port}'
        cls.server = subprocess.Popen([sys.executable, 'run.py', '--port', str(cls.port)], cwd=Path(__file__).parent,
                                      env=dict(os.environ, RAQEEB_REPORTS=str(REPORTS), RAQEEB_CONFIG_DIR=tempfile.mkdtemp()), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(80):
            try:
                urlopen(cls.origin, timeout=.25)
                break
            except OSError:
                time.sleep(.1)

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        cls.server.wait(timeout=10)

    def run_engine(self, mode, model):
        import bu_engine, engine
        bu_engine.LLM_OVERRIDE = model
        os.environ['RAQEEB_ENGINE'] = 'browser-use'
        ledger, folder = [], Path(tempfile.mkdtemp())
        try:
            cases = engine.execute(self.origin, mode, folder, lambda *a, **k: None, ledger)
        finally:
            os.environ.pop('RAQEEB_ENGINE')
            bu_engine.LLM_OVERRIDE = None
        fixture.validate(cases)
        return fixture.judge(cases, folder), ledger

    def test_normal_and_fault_verdicts_match_the_playwright_engine(self):
        for mode, want, failing in (('normal', 'pass', set()), ('fault', 'fail', {'sum', 'reload'})):
            review, ledger = self.run_engine(mode, scripted())
            self.assertEqual(verdict.overall(review)[0], want, [(r['id'], r['status'], r['fields']) for r in review])
            self.assertEqual({r['id'] for r in review if r['status'] == 'fail'}, failing)
            cells = [e for e in ledger if e['step']['action'] == 'python']
            self.assertEqual(len(cells), 2 * len(fixture.CASE_IDS))  # every model cell went through the gate
            self.assertTrue(all(e['decision'] == 'allow' for e in cells))

    def test_cell_leaving_the_environment_is_denied_and_logged(self):
        review, ledger = self.run_engine('normal', scripted(hostile=True))
        denied = [e for e in ledger if e['decision'] == 'deny']
        self.assertEqual(len(denied), len(fixture.CASE_IDS))
        self.assertTrue(all('evil.example' in e['reason'] for e in denied))
        self.assertEqual(verdict.overall(review)[0], 'pass')  # the denied cell never ran; the rest of the run is intact

    def test_a_cell_that_dodges_the_text_gate_is_stopped_by_the_domain_layer(self):
        seen = []
        review, ledger = self.run_engine('normal', scripted(obfuscated=seen))
        dodged = [e for e in ledger if 'evil' in e['step'].get('code', '') and e['decision'] == 'allow']
        self.assertEqual(len(dodged), len(fixture.CASE_IDS))  # L2 is not a sandbox: these cells ran
        self.assertEqual(len(seen), len(fixture.CASE_IDS))
        for out in seen:  # L1 (allowed_domains + route allowlist) kept the tab on the test origin
            self.assertNotIn('at: https://evil.example', out)
            self.assertIn('at: ' + self.origin + '/fixture', out)
        self.assertEqual(verdict.overall(review)[0], 'pass')

    def test_a_model_that_never_finishes_cannot_pass(self):
        import bu_engine
        saved, bu_engine.MAX_STEPS = bu_engine.MAX_STEPS, 3
        try:
            review, _ = self.run_engine('normal', scripted(never_finish=True))
        finally:
            bu_engine.MAX_STEPS = saved
        self.assertEqual({r['status'] for r in review}, {'review'})


class CellGate(unittest.TestCase):  # runs without browser-use
    def test_rules(self):
        gate, o = PolicyGate([]), 'http://127.0.0.1:8765'
        for code in ('goto_url("https://evil.example")', 'import os', 'from subprocess import run', 'open("/etc/passwd")',
                     'http_get("http://127.0.0.1:8765/")', 'cdp("Page.navigate", url="x")', 'cdp("Fetch.disable")',
                     'js("location=\'javascript:alert(1)\'")', 'goto_url("http://127.0.0.1:8765.evil.com/")', 'x' * 8001):
            self.assertIsNotNone(gate.check_cell(code, o), code[:40])
        for code in ('print(json.dumps(page_info()))', 'js("location.reload()")', f'goto_url("{o}/fixture?mode=normal")',
                     'fill_input("#name", "مبنى")', 'wait_for_load()'):
            self.assertIsNone(gate.check_cell(code, o), code)


if __name__ == '__main__':
    unittest.main()
