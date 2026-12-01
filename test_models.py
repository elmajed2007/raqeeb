"""0.11 model registry: any number of AI models of four provider kinds, roles for BASEER and for review, one key
per model, a connection test. No provider is called: a local fake stands in for an OpenAI-compatible service."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import json, os, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import llm, run, settings
from test_settings import Isolated, call

KEY = 'sk-model-' + 'Z9y8X7w6' * 4


def local(mid='local-qwen', port=11434):
    return {'id': mid, 'name': 'Qwen على جهازي', 'kind': 'openai-compatible', 'model': 'qwen2.5:14b',
            'base_url': f'http://localhost:{port}/v1'}


class Registry(Isolated):
    def setUp(self):
        super().setUp()
        run.ORIGIN = 'http://127.0.0.1:9'

    def test_add_models_roles_and_keys_that_never_come_back(self):
        models = [local(), {'id': 'deepseek', 'name': 'DeepSeek', 'kind': 'openai-compatible', 'model': 'deepseek-chat',
                            'base_url': 'https://api.deepseek.com/v1'},
                  {'id': 'claude', 'name': 'Claude', 'kind': 'anthropic', 'model': 'claude-x'}]
        code, body = call('POST', '/api/settings', {'engine': 'browser-use', 'models': models,
                                                     'roles': {'examiner': 'deepseek', 'review': ['claude', 'local-qwen']},
                                                     'model_keys': {'deepseek': KEY}})
        self.assertEqual(code, 200, body)
        code, body = call('GET', '/api/settings')
        self.assertNotIn(KEY, body)
        v = json.loads(body)
        self.assertEqual([m['id'] for m in v['models']], ['local-qwen', 'deepseek', 'claude'])
        self.assertEqual(v['roles'], {'examiner': 'deepseek', 'review': ['claude', 'local-qwen']})
        self.assertEqual(v['model_keys']['deepseek'], {'saved': True, 'source': 'file', 'last4': KEY[-4:]})
        self.assertFalse(v['model_keys']['claude']['saved'])
        self.assertEqual(settings.effective()['model'], 'deepseek-chat')
        self.assertEqual([m['id'] for m in settings.review_models()], ['claude', 'local-qwen'])
        self.assertNotIn(KEY, (Path(os.environ['RAQEEB_CONFIG_DIR']) / 'settings.json').read_text())

    def test_a_built_in_kind_without_its_own_key_uses_the_provider_key(self):
        settings.save({'models': [{'id': 'c', 'name': 'C', 'kind': 'anthropic', 'model': 'claude-x'}],
                       'roles': {'examiner': 'c', 'review': []}})
        store = settings.KeyStore()
        self.assertEqual(store.model_key(settings.examiner_model()), (None, None))
        store.set('anthropic', KEY)
        self.assertEqual(store.model_key(settings.examiner_model()), (KEY, 'provider'))
        store.set_model_key('c', 'own-key-123456')
        self.assertEqual(store.model_key(settings.examiner_model())[0], 'own-key-123456')

    def test_removing_a_model_removes_its_key(self):
        settings.apply({'models': [local()], 'roles': {'examiner': '', 'review': []}, 'model_keys': {'local-qwen': KEY}})
        self.assertEqual(settings.KeyStore().model_key(local())[0], KEY)
        settings.apply({'models': [], 'roles': {'examiner': '', 'review': []}})
        self.assertIsNone(settings.KeyStore().model_key(local())[0])

    def test_refusals(self):
        ok = local()
        bad = [
            {'models': [dict(ok, base_url='http://example.com/v1')]},          # plain http only to this computer
            {'models': [dict(ok, base_url='https://x.example/v1?k=1')]},       # no query
            {'models': [{k: v for k, v in ok.items() if k != 'base_url'}]},     # compatible needs a base_url
            {'models': [{'id': 'a', 'name': 'A', 'kind': 'anthropic', 'model': 'm', 'base_url': 'https://x.example'}]},
            {'models': [ok, ok]},                                               # duplicate id
            {'models': [dict(ok, kind='evil')]},
            {'models': [dict(ok, id='Bad Id')]},
            {'models': [dict(ok, name='')]},
            {'models': [dict(ok, model='a b')]},
            {'models': [dict(ok, extra=1)]},
            {'models': [ok], 'roles': {'examiner': 'nope', 'review': []}},
            {'models': [ok], 'roles': {'examiner': '', 'review': ['nope']}},
            {'models': [local(f'm{i}') for i in range(6)], 'roles': {'examiner': '', 'review': [f'm{i}' for i in range(6)]}},
            {'models': [ok], 'roles': {'examiner': '', 'review': []}, 'model_keys': {'ghost': KEY}},
            {'engine': 'browser-use', 'models': [dict(ok, model='bu-4')], 'roles': {'examiner': 'local-qwen', 'review': []}},
        ]
        for b in bad:
            code, body = call('POST', '/api/settings', b)
            self.assertEqual(code, 400, (b, body))
        self.assertEqual(json.loads(call('GET', '/api/settings')[1])['models'], [])  # nothing half-saved

    def test_settings_from_before_0_11_become_registry_entries(self):
        cfg = Path(os.environ['RAQEEB_CONFIG_DIR'])
        cfg.mkdir(parents=True, exist_ok=True)
        (cfg / 'settings.json').write_text(json.dumps({'engine': 'browser-use', 'examiner': {'provider': 'openai', 'model': 'gpt-x'},
                                                       'review': {'openai_model': 'g', 'claude_model': 'c'}}))
        s = settings.load()
        self.assertEqual([(m['id'], m['kind'], m['model']) for m in s['models']],
                         [('examiner', 'openai', 'gpt-x'), ('review-openai', 'openai', 'g'), ('review-claude', 'anthropic', 'c')])
        self.assertEqual(s['roles'], {'examiner': 'examiner', 'review': ['review-openai', 'review-claude']})

    def test_builds_a_compatible_model_for_baseer(self):
        try:
            import pydantic_ai  # noqa: F401
        except ImportError:
            self.skipTest('pydantic-ai (browser-use) not installed')
        import bu_engine
        settings.save({'engine': 'browser-use', 'models': [local()], 'roles': {'examiner': 'local-qwen', 'review': []}})
        m = bu_engine.resolve_llm()  # a model on this computer needs no key
        self.assertEqual(m.model_name, 'qwen2.5:14b')
        self.assertIn('localhost:11434', str(m.client.base_url))
        remote = dict(local(), base_url='https://api.deepseek.com/v1')
        settings.save({'models': [remote]})
        with self.assertRaises(settings.ConfigError):  # a remote service does
            bu_engine.resolve_llm()

    # ---- findings of the independent verification (0.11)
    def test_a_deleted_examiner_model_no_longer_drives_runs(self):  # P1
        cfg = Path(os.environ['RAQEEB_CONFIG_DIR'])
        cfg.mkdir(parents=True, exist_ok=True)
        (cfg / 'settings.json').write_text(json.dumps({'engine': 'browser-use', 'examiner': {'provider': 'openai', 'model': 'gpt-old'}}))
        self.assertEqual(settings.effective()['model'], 'gpt-old')  # migrated
        settings.apply({'models': [], 'roles': {'examiner': '', 'review': []}})
        self.assertIsNone(settings.examiner_model())
        self.assertEqual(settings.effective()['model'], '')
        self.assertEqual(settings.load()['examiner']['model'], '')
        code, body = call('GET', '/api/info')
        self.assertEqual(json.loads(body)['model'], '')

    def test_a_refused_save_writes_nothing(self):  # P2
        settings.apply({'models': [local()], 'roles': {'examiner': '', 'review': []}})
        for bad in ({'models': [local(), dict(local('x'), name='X')], 'model_keys': {'x': 'short'}},
                    {'engine': 'browser-use', 'keys': {'openai': 'tooshort'}}):
            code, _ = call('POST', '/api/settings', bad)
            self.assertEqual(code, 400, bad)
        s = settings.load()
        self.assertEqual(([m['id'] for m in s['models']], s['engine']), (['local-qwen'], 'playwright'))

    def test_display_names_are_unique(self):  # P2: review results are labelled by name
        code, _ = call('POST', '/api/settings', {'models': [local('a'), dict(local('b'), name=' qwen على جهازي ')]})
        self.assertEqual(code, 400)

    def test_legacy_review_call_keeps_registry_reviewers(self):  # P3
        settings.apply({'models': [local()], 'roles': {'examiner': '', 'review': ['local-qwen']}})
        settings.save({'review': {'openai_model': 'g', 'claude_model': ''}})
        self.assertEqual(settings.load()['roles']['review'], ['local-qwen', 'review-openai'])

    def test_a_key_never_follows_its_model_to_another_service(self):  # P3
        settings.apply({'models': [local()], 'roles': {'examiner': '', 'review': []}, 'model_keys': {'local-qwen': KEY}})
        settings.apply({'models': [dict(local(), base_url='https://other.example/v1')], 'roles': {'examiner': '', 'review': []}})
        self.assertIsNone(settings.KeyStore().model_key(local())[0])

    def test_base_url_hosts_and_ports(self):  # P3
        for bad in ('https://..', 'https://-', 'https://localhost:99999', 'https://a@b.example', 'http://localhost.evil.com'):
            with self.assertRaises(ValueError, msg=bad):
                settings.check_base_url(bad)
        self.assertEqual(settings.check_base_url('https://openrouter.ai/api/v1/'), 'https://openrouter.ai/api/v1')


class Chat(unittest.TestCase):
    def test_each_kind_speaks_its_own_api(self):
        seen = []

        def fake(url, headers, body):
            seen.append((url, headers, body))
            if url == llm.OPENAI:
                return {'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': 'A'}]}]}
            if url == llm.CLAUDE:
                return {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'B'}]}
            return {'choices': [{'finish_reason': 'stop', 'message': {'content': 'C'}}]}
        cases = [({'kind': 'openai', 'model': 'o'}, 'k1', 'A'), ({'kind': 'anthropic', 'model': 'a'}, 'k2', 'B'),
                 ({'kind': 'google', 'model': 'g'}, 'k3', 'C'), (local(), '', 'C')]
        for m, key, want in cases:
            self.assertEqual(llm.chat(m, key, 'sys', 'user', 10, fake), want)
        self.assertEqual(seen[2][0], llm.GOOGLE_OPENAI + '/chat/completions')
        self.assertEqual(seen[3][0], 'http://localhost:11434/v1/chat/completions')
        self.assertNotIn('Authorization', seen[3][1])  # no key, no header
        self.assertIs(seen[0][2]['store'], False)

    def test_an_empty_reply_is_not_a_success(self):  # P3
        for out in ({}, {'choices': []}, {'choices': [{'message': {'content': '  '}}]}):
            with self.assertRaises(ValueError, msg=out):
                llm.chat(local(), '', 's', 'u', 10, lambda u, h, p, o=out: o)

    def test_local_calls_bypass_any_proxy(self):  # P3: the key must not leave the machine through http_proxy
        seen = []

        class Proxy(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append(self.path)
                self.send_response(500)
                self.end_headers()

            def log_message(self, *a):
                pass
        proxy = HTTPServer(('127.0.0.1', 0), Proxy)
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        svc = HTTPServer(('127.0.0.1', 0), FakeService)
        threading.Thread(target=svc.serve_forever, daemon=True).start()
        saved = {k: os.environ.get(k) for k in ('http_proxy', 'HTTP_PROXY', 'no_proxy', 'NO_PROXY')}
        os.environ.update(http_proxy=f'http://127.0.0.1:{proxy.server_port}', HTTP_PROXY=f'http://127.0.0.1:{proxy.server_port}')
        for k in ('no_proxy', 'NO_PROXY'):
            os.environ.pop(k, None)
        try:
            self.assertEqual(llm.chat(local(port=svc.server_port), KEY, 's', 'u', 10), 'OK from qwen2.5:14b')
            self.assertEqual(seen, [])
        finally:
            for k, v in saved.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
            for srv in (proxy, svc):
                srv.shutdown()
                srv.server_close()

    def test_review_by_any_number_of_models(self):
        from model_review import IDS, assess
        rows = [{'case': k, 'result': 'pass', 'observation': 'matches_fixture'} for k in IDS]
        answer = json.dumps({'cases': [{'id': k, 'verdict': 'pass'} for k in IDS]})

        def fake(url, headers, body):
            if url.endswith('/chat/completions'):
                return {'choices': [{'finish_reason': 'stop', 'message': {'content': answer}}]}
            return {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': answer}]}
        reviewers = [('Claude', {'kind': 'anthropic', 'model': 'c'}, 'k'), ('Qwen', local(), ''),
                     ('Gemini', {'kind': 'google', 'model': 'g'}, 'k')]
        out = assess(rows, reviewers, fake)
        self.assertEqual(set(out['providers']), {'Claude', 'Qwen', 'Gemini'})
        self.assertTrue(all(c['agreement'] for c in out['comparison']))


class FakeService(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.headers.get('Authorization') != 'Bearer ' + KEY:
            self.send_response(401)
            self.end_headers()
            return
        out = json.dumps({'choices': [{'finish_reason': 'stop', 'message': {'content': 'OK from ' + body['model']}}]}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


class ConnectionTest(Isolated):
    @classmethod
    def setUpClass(cls):
        cls.svc = HTTPServer(('127.0.0.1', 0), FakeService)
        threading.Thread(target=cls.svc.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.svc.shutdown()
        cls.svc.server_close()

    def test_button_reports_ok_or_a_named_problem_and_never_the_key(self):
        run.ORIGIN = 'http://127.0.0.1:9'
        m = local(port=self.svc.server_port)
        settings.apply({'models': [m], 'roles': {'examiner': '', 'review': []}, 'model_keys': {m['id']: KEY}})
        code, body = call('POST', '/api/models/test', {'id': m['id']})
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), {'ok': True, 'reply': 'OK from qwen2.5:14b'})
        settings.apply({'model_keys': {m['id']: 'wrong-key-123'}})
        code, body = call('POST', '/api/models/test', {'id': m['id']})
        self.assertIn('HTTP 401', json.loads(body)['error'])
        self.assertNotIn('wrong-key-123', body)
        self.assertEqual(json.loads(call('POST', '/api/models/test', {'id': 'ghost'})[1])['ok'], False)
        self.assertEqual(call('POST', '/api/models/test', {'id': m['id']}, origin='http://evil')[0], 403)


if __name__ == '__main__':
    unittest.main()
