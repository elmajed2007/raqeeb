"""Optional two-provider commentary on synthetic, minimized QA evidence."""
import argparse
import json
import os
import ssl
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
import re
from fixture import CASE_IDS as IDS, oracle
from signing import load_verified

STATES = {'pass':'pass','fail':'fail','review':'needs_review'}
OPENAI = 'https://api.openai.com/v1/responses'
CLAUDE = 'https://api.anthropic.com/v1/messages'

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def http(url, headers, payload):
    opener=build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))
    req=Request(url,data=json.dumps(payload,ensure_ascii=False).encode('utf-8'),
                headers={'Content-Type':'application/json',**headers},method='POST')
    with opener.open(req,timeout=22) as resp:
        raw=resp.read(512001)
    if len(raw)>512000:
        raise ValueError('provider response exceeds cap')
    return json.loads(raw)

def minimized(path):
    """Only a report whose signature verifies is summarised; its verdict is re-judged from its own observations."""
    body, review = load_verified(path)
    if body.get('type')=='site':  # A5-002: link audits — per check, whether both browsers met its rule
        return [{'case':v['id'],'result':STATES[v['status']],
                 'observation':'meets_rule' if v['status']=='pass' else 'breaks_rule' if v['status']=='fail' else 'browsers_disagree'}
                for v in review]
    rows=[]
    for v in review:
        if v['id']=='sum':
            total=next(f for f in v['fields'] if f['field']=='total')
            score=total['examiner'] if total['examiner']==total['reviewer'] else 'examiner_reviewer_disagree'
        else:
            score='matches_fixture' if v['status']=='pass' else 'does_not_match_fixture'
        rows.append({'case':v['id'],'result':STATES[v['status']],'observation':score})
    return rows

def parse_answer(s,ids=IDS):
    s=s.strip()
    m=re.fullmatch(r'```[A-Za-z0-9_-]*\s*\n?(.*?)\n?\s*```',s,re.S)  # A1-004: any fence, any language tag
    d=json.loads(m.group(1) if m else s)
    if not isinstance(d,dict) or set(d)!={'cases'} or not isinstance(d['cases'],list):
        raise ValueError('invalid review format')
    out={}
    for e in d['cases']:
        if not isinstance(e,dict) or set(e)!={'id','verdict'} or e['id'] not in ids or e['id'] in out or e['verdict'] not in ('pass','fail','needs_review'):
            raise ValueError('invalid case review')
        out[e['id']]=e['verdict']
    if set(out)!=set(ids):
        raise ValueError('incomplete review')
    return out

def assess(rows,config,transport=http):
    ids=tuple(r['case'] for r in rows)
    site=ids!=tuple(IDS)
    spec=('Review these '+('read-only web page checks (each row: did both independent browsers meet the rule)' if site
          else 'synthetic functional QA observations')+'. The allowed case IDs are '+', '.join(ids)+'. '
          +('' if site else 'The sum is expected to be '+oracle()['sum']['total']+'. ')+'Keep needs_review when evidence was unverified. '
          'Return JSON only with exactly {"cases":[{"id":"create","verdict":"pass"}]} using one entry for each of the '
          +str(len(ids))+' cases and only pass, fail, or needs_review. No prose or additional keys.')
    data=json.dumps(rows,ensure_ascii=True)
    verdicts={}
    for provider in ('openai','claude'):
        model,key=config[provider]
        try:
            if provider=='openai':
                response=transport(OPENAI,{'Authorization':'Bearer '+key},
                     {'model':model,'input':spec+'\n'+data,'max_output_tokens':1000,'store':False,
                      'text':{'format':{'type':'json_object'}}})
                if response.get('status')!='completed':
                    raise ValueError('incomplete provider response')
                raw=''.join(c.get('text','') for message in response.get('output',[]) if message.get('type')=='message'
                            for c in message.get('content',[]) if c.get('type')=='output_text')
            else:
                response=transport(CLAUDE,{'x-api-key':key,'anthropic-version':'2023-06-01'},
                    {'model':model,'max_tokens':700,'system':spec,'messages':[{'role':'user','content':data}]})
                if response.get('stop_reason')!='end_turn':
                    raise ValueError('incomplete provider response')
                raw=''.join(c.get('text','') for c in response.get('content',[]) if c.get('type')=='text')
            verdicts[provider]={'state':'reviewed','verdicts':parse_answer(raw,ids)}
        except HTTPError as e:
            verdicts[provider]={'state':'unavailable','error':'HTTP '+str(e.code)}
        except (OSError,ValueError,TypeError,KeyError,AttributeError):  # OSError covers URLError, resets, timeouts
            verdicts[provider]={'state':'unavailable','error':'transport or format'}
    per_case=[]
    for row in rows:
        cid=row['case']
        signals={k:v.get('verdicts',{}).get(cid) for k,v in verdicts.items()}
        per_case.append({'id':cid,'deterministic':row['result'],'opinions':signals,
                         'agreement':all(d==row['result'] for d in signals.values())})
    return {'providers':verdicts,'comparison':per_case,'note':'Model opinions never override deterministic results.'}

def review_config():
    """Models and keys for the optional two-model review: Settings (models + keyring), env variables overriding."""
    import settings
    s,store=settings.load(),settings.KeyStore()
    return {'openai':(os.environ.get('RAQEEB_OPENAI_MODEL','').strip() or s['review']['openai_model'], store.get('openai') or ''),
            'claude':(os.environ.get('RAQEEB_CLAUDE_MODEL','').strip() or s['review']['claude_model'], store.get('anthropic') or '')}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('report',type=Path)
    p.add_argument('--send-synthetic',action='store_true',help='explicitly permit two external API calls; providers may charge')
    a=p.parse_args()
    try:
        rows=minimized(a.report)
    except (OSError,ValueError) as e:  # A1-002: a clear refusal, never a traceback
        print('Report refused: '+str(e),file=sys.stderr);return 4
    if not a.send_synthetic:
        print(json.dumps({'mode':'preview_no_network','data':rows},indent=2));return 0
    cfg=review_config()
    if not all(all(pair) for pair in cfg.values()):
        print('Set both review models and both API keys in Raqeeb Settings (or the environment variables).',file=sys.stderr);return 2
    out=assess(rows,cfg)
    print(json.dumps(out,indent=2))
    return 0 if all(x['state']=='reviewed' for x in out['providers'].values()) else 3

if __name__=='__main__': sys.exit(main())
