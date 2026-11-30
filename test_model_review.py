import testenv  # noqa: F401
import json
import unittest
from urllib.error import HTTPError
from model_review import assess, parse_answer, OPENAI, CLAUDE, IDS
CFG={'openai':('g-test','openai-synthetic-secret'),'claude':('c-test','claude-synthetic-secret')}
ROWS=[{'case':k,'result':'fail' if k=='sum' else 'pass','observation':'240' if k=='sum' else 'matches_fixture'} for k in IDS]
class ProviderContract(unittest.TestCase):
    def test_independent_conflict_is_visible(self):
        seen=[]
        def fake(url, headers, body):
            seen.append(url)
            self.assertNotIn('tools',body)
            self.assertNotIn('secret',json.dumps(body))
            v=json.dumps({'cases':[{'id':k,'verdict':'fail' if k=='sum' and url==OPENAI else 'pass'} for k in IDS]})
            if url==OPENAI:
                self.assertIs(body['store'],False)
                return {'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':v}]}]}
            return {'stop_reason':'end_turn','content':[{'type':'text','text':v}]}
        result=assess(ROWS,CFG,fake)
        self.assertEqual(seen,[OPENAI,CLAUDE])
        self.assertEqual(result['comparison'][1]['deterministic'],'fail')
        self.assertFalse(result['comparison'][1]['agreement'])
    def test_provider_error_does_not_modify_evidence(self):
        def fake(url, headers, body):
            raise HTTPError(url,401,'secret not printable',{},None)
        result=assess(ROWS,CFG,fake)
        self.assertEqual(result['providers']['openai']['error'],'HTTP 401')
        self.assertEqual(result['comparison'][1]['deterministic'],'fail')
    def test_duplicate_or_missing_case_refused(self):
        with self.assertRaises(ValueError):parse_answer('{"cases":[]}')
if __name__=='__main__':unittest.main()
