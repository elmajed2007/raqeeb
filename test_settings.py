"""Settings: provider, model and keys are user settings. Keys are write-only through the API, private on disk, never
in reports; a run with incomplete settings stops with a clear message before any browser starts."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import io, json, os, stat, tempfile, unittest
from pathlib import Path

import run, settings

KEY = 'sk-test-' + 'A1b2C3d4' * 4  # fake, 40 chars


def call(method, path, body=None, origin='http://127.0.0.1:9', ctype='application/json'):
    raw = json.dumps(body).encode() if body is not None else b''
    env = {'REQUEST_METHOD': method, 'PATH_INFO': path, 'QUERY_STRING': '', 'HTTP_HOST': '127.0.0.1:9',
           'CONTENT_TYPE': ctype, 'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw)}
    if origin:
        env['HTTP_ORIGIN'] = origin
    seen = {}
    out = b''.join(run.serve(env, lambda s, h: seen.update(status=s)))
    return int(seen['status'][:3]), out.decode()


class Isolated(unittest.TestCase):
    """Each test gets its own settings folder and leaves the process as it found it."""
    def setUp(self):
        self._saved_config = os.environ['RAQEEB_CONFIG_DIR']
        os.environ['RAQEEB_CONFIG_DIR'] = tempfile.mkdtemp()

    def tearDown(self):
        os.environ['RAQEEB_CONFIG_DIR'] = self._saved_config


class Settings(Isolated):
    def setUp(self):
        super().setUp()
        run.ORIGIN = 'http://127.0.0.1:9'

    def test_defaults_have_no_model_and_no_key(self):
        code, body = call('GET', '/api/settings')
        v = json.loads(body)
        self.assertEqual((code, v['engine'], v['examiner']['model']), (200, 'playwright', ''))
        self.assertFalse(any(k['saved'] for k in v['keys'].values()))
        self.assertEqual(v['key_backend'], 'file')

    def test_save_provider_model_and_key_which_never_comes_back(self):
        code, body = call('POST', '/api/settings', {'engine': 'browser-use', 'examiner': {'provider': 'openai', 'model': 'my-model-1'},
                                                     'keys': {'openai': KEY}})
        self.assertEqual(code, 200, body)
        self.assertNotIn(KEY, body)
        code, body = call('GET', '/api/settings')
        self.assertNotIn(KEY, body)
        v = json.loads(body)
        self.assertEqual((v['engine'], v['examiner']), ('browser-use', {'provider': 'openai', 'model': 'my-model-1'}))
        self.assertEqual(v['keys']['openai'], {'saved': True, 'source': 'file', 'last4': KEY[-4:]})
        cfg = Path(os.environ['RAQEEB_CONFIG_DIR'])
        for f in ('settings.json', 'secrets.json'):
            self.assertEqual(stat.S_IMODE((cfg / f).stat().st_mode), 0o600, f)
        self.assertNotIn(KEY, (cfg / 'settings.json').read_text())
        self.assertEqual(settings.KeyStore().get('openai'), KEY)
        self.assertEqual(json.loads(call('POST', '/api/settings', {'keys': {'openai': None}})[1])['keys']['openai']['saved'], False)

    def test_refusals(self):
        o = run.ORIGIN
        self.assertEqual(call('POST', '/api/settings', {'engine': 'playwright'}, origin=None)[0], 403)
        self.assertEqual(call('POST', '/api/settings', {'engine': 'playwright'}, origin='http://evil')[0], 403)
        self.assertEqual(call('POST', '/api/settings', {'engine': 'playwright'}, ctype='text/plain')[0], 415)
        for bad in ({'engine': 'x'}, {'examiner': {'provider': 'evil'}}, {'examiner': {'model': 'a b'}},
                    {'engine': 'browser-use', 'examiner': {'model': 'bu-4.0'}}, {'keys': {'openai': 'short'}},
                    {'keys': {'evil': KEY}}, {'show_examiner_window': 'yes'}):
            code, body = call('POST', '/api/settings', bad, origin=o)
            self.assertEqual(code, 400, bad)
        run.RUNS['c' * 32] = {'state': 'running', 'events': []}
        try:
            self.assertEqual(call('POST', '/api/settings', {'engine': 'playwright'})[0], 409)
        finally:
            run.RUNS.pop('c' * 32)

    def test_env_overrides_settings(self):
        settings.save({'engine': 'playwright', 'examiner': {'provider': 'anthropic', 'model': 'a'}})
        os.environ.update(RAQEEB_ENGINE='browser-use', RAQEEB_BU_LLM='openai:b', RAQEEB_HEADED='1')
        try:
            self.assertEqual(settings.effective(), {'engine': 'browser-use', 'provider': 'openai', 'model': 'b',
                                                    'show_examiner_window': True})
        finally:
            for v in ('RAQEEB_ENGINE', 'RAQEEB_BU_LLM', 'RAQEEB_HEADED'):
                os.environ.pop(v)

    def test_incomplete_settings_stop_the_run_with_a_message(self):
        settings.save({'engine': 'browser-use', 'examiner': {'provider': 'anthropic', 'model': ''}})
        saved, run.REPORTS = run.REPORTS, Path(tempfile.mkdtemp())
        rid = 'd' * 32
        run.RUNS[rid] = {'state': 'running', 'events': []}
        try:
            run.execute(rid, run.BY_NAME['normal'], {'scenario': 'normal'})
            self.assertEqual(run.RUNS[rid]['state'], 'error')
            last = run.RUNS[rid]['events'][-1]['label']
            self.assertTrue('اختر نموذج الفاحص' in last or 'browser_use' in last or 'ModuleNotFound' in last, last)
        finally:
            run.REPORTS = saved
            run.RUNS.pop(rid, None)

    def test_migrates_keys_out_of_the_old_env_file(self):
        env_file = Path(tempfile.mkdtemp()) / 'env'
        env_file.write_text(f'RAQEEB_ENGINE=browser-use\nANTHROPIC_API_KEY={KEY}\nRAQEEB_PORT=8765\n')
        settings.migrate_env_file(env_file)
        self.assertNotIn(KEY, env_file.read_text())
        self.assertIn('RAQEEB_PORT=8765', env_file.read_text())
        self.assertEqual(settings.KeyStore().get('anthropic'), KEY)


class ModelFromSettings(Isolated):

    def test_builds_the_chosen_provider_with_its_key(self):
        try:
            import pydantic_ai  # noqa: F401
        except ImportError:
            self.skipTest('pydantic-ai (browser-use) not installed')
        import bu_engine
        settings.save({'engine': 'browser-use', 'examiner': {'provider': 'anthropic', 'model': 'claude-test'}})
        with self.assertRaises(settings.ConfigError):  # no key yet
            bu_engine.resolve_llm()
        settings.KeyStore().set('anthropic', KEY)
        m = bu_engine.resolve_llm()
        self.assertEqual((m.system, m.model_name), ('anthropic', 'claude-test'))
        settings.save({'examiner': {'provider': 'openai', 'model': 'gpt-test'}})
        settings.KeyStore().set('openai', KEY)
        self.assertEqual(bu_engine.resolve_llm().system, 'openai')
        self.assertNotIn('ANTHROPIC_API_KEY', os.environ)  # keys passed explicitly, never via the environment


if __name__ == '__main__':
    unittest.main()
