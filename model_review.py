"""Optional commentary by one or more AI models on minimized QA evidence (0.11: any model in the registry).
Model opinions are shown beside the deterministic verdict and never change it."""
import argparse
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError
import re
from fixture import CASE_IDS as IDS, oracle
from llm import CLAUDE, OPENAI, chat, http, needs_key  # noqa: F401  (OPENAI, CLAUDE: endpoints tests check)
from modes import load_verified

STATES = {'pass':'pass','fail':'fail','review':'needs_review'}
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

LEGACY={'openai':'openai','claude':'anthropic'}

def _reviewers(config):
    """[(label, model entry, key)]: the registry's review models, or the older {'openai':(model,key),'claude':(...)}."""
    if isinstance(config,dict):
        return [(label,{'id':label,'name':label,'kind':LEGACY[label],'model':model},key) for label,(model,key) in config.items()]
    return list(config)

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
    for label,model,key in _reviewers(config):
        try:
            raw=chat(model,key,spec,data,1000,transport,json_mode=True)
            verdicts[label]={'state':'reviewed','model':model['model'],'verdicts':parse_answer(raw,ids)}
        except HTTPError as e:
            verdicts[label]={'state':'unavailable','model':model['model'],'error':'HTTP '+str(e.code)}
        except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError):  # OSError covers URLError, resets, timeouts
            verdicts[label]={'state':'unavailable','model':model['model'],'error':'transport or format'}
    per_case=[]
    for row in rows:
        cid=row['case']
        signals={k:v.get('verdicts',{}).get(cid) for k,v in verdicts.items()}
        per_case.append({'id':cid,'deterministic':row['result'],'opinions':signals,
                         'agreement':all(d==row['result'] for d in signals.values())})
    return {'providers':verdicts,'comparison':per_case,'note':'Model opinions never override deterministic results.'}

def review_config():
    """Review models from Settings → «النماذج» (role «مراجعة»), each with its key. Env RAQEEB_OPENAI_MODEL /
    RAQEEB_CLAUDE_MODEL, when set, use the older two-provider review."""
    import settings
    store=settings.KeyStore()
    env={'openai':os.environ.get('RAQEEB_OPENAI_MODEL','').strip(),'claude':os.environ.get('RAQEEB_CLAUDE_MODEL','').strip()}
    if any(env.values()):  # as before 0.11: each variable overrides its own reviewer; the other comes from Settings
        legacy=settings.load()['review']
        models={'openai':env['openai'] or legacy['openai_model'],'claude':env['claude'] or legacy['claude_model']}
        return {k:(v,store.get(LEGACY[k]) or '') for k,v in models.items() if v}
    out=[]
    for m in settings.review_models():
        key,_=store.model_key(m)
        out.append((m['name'],m,key or ''))
    return out

def _ready(cfg):
    """Every reviewer has a model, and a key unless it is a model on this computer."""
    return bool(cfg) and all(model['model'] and (key or not needs_key(model)) for _,model,key in _reviewers(cfg))

def main():
    p=argparse.ArgumentParser()
    p.add_argument('report',type=Path)
    p.add_argument('--send-synthetic',action='store_true',help='explicitly permit one call per review model; providers may charge')
    a=p.parse_args()
    try:
        rows=minimized(a.report)
    except (OSError,ValueError) as e:  # A1-002: a clear refusal, never a traceback
        print('Report refused: '+str(e),file=sys.stderr);return 4
    if not a.send_synthetic:
        print(json.dumps({'mode':'preview_no_network','data':rows},indent=2));return 0
    cfg=review_config()
    if not _ready(cfg):
        print('Choose review models (and their keys) in Raqeeb Settings → Models, or set the environment variables.',file=sys.stderr);return 2
    out=assess(rows,cfg)
    print(json.dumps(out,indent=2))
    return 0 if all(x['state']=='reviewed' for x in out['providers'].values()) else 3

if __name__=='__main__': sys.exit(main())
