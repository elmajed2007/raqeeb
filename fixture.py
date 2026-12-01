"""The built-in fixture: a synthetic contracting platform served by Raqeeb itself (scenarios.json).

Owns its scenario, its business-rule oracle, its report schema and its judge. The examiner engines (engine.py,
bu_engine.py) replay it; the verdict rule itself lives in verdict.py.
"""
import json, re, unicodedata
from pathlib import Path

from verdict import SHA256, case_result, case_status, evidence_ok, field_status, normalize_number

ROOT = Path(__file__).resolve().parent
SCENARIOS = json.loads((ROOT / 'scenarios.json').read_text(encoding='utf-8'))
CASE_IDS = tuple(c['id'] for c in SCENARIOS['cases'])
FIELDS = SCENARIOS['observe']
MSG_NAME = 'اسم المشروع مطلوب'
MSG_VALUE = 'قيمة المشروع مطلوبة'


def normalize(field, raw):
    kind = FIELDS[field]['kind']
    if raw is None:
        return None
    if kind == 'number':  # a malformed rendering stays comparable (both sides saw it) but never equals a number
        n = normalize_number(raw)
        return n if n is not None else 'malformed:' + str(raw).strip()
    if kind == 'texts':
        return [unicodedata.normalize('NFKC', x).strip() for x in raw]
    return unicodedata.normalize('NFKC', raw).strip()


# ---------------------------------------------------------------- oracle (X-001, A1-005)
def oracle():
    """Expected observations per case, derived from the business rules and the scenario inputs alone.
    Rules (README): a project needs a non-empty name and a whole value >= 1; total = sum of accepted values;
    rows persist across a reload; a reload clears the message and the form."""
    rows, form, message, expected = [], {'اسم المشروع': '', 'قيمة المشروع': ''}, '', {}
    for case in SCENARIOS['cases']:
        for step in case['steps']:
            if step['action'] == 'fill':
                form[step['label']] = step['value']
            elif step['action'] == 'click':
                name, value = form['اسم المشروع'].strip(), form['قيمة المشروع'].strip()
                if not name:
                    message = MSG_NAME
                elif not re.fullmatch(r'\d+', value) or int(value) < 1:
                    message = MSG_VALUE
                else:
                    rows.append((name, int(value)))
                    message = ''
                    form = {k: '' for k in form}
            elif step['action'] == 'reload':
                message, form = '', {k: '' for k in form}
        state = {'names': [n for n, _ in rows], 'count': str(len(rows)),
                 'total': str(sum(v for _, v in rows)), 'validation': message}
        expected[case['id']] = {f: state[f] for f in case['fields']}
    return expected


# ---------------------------------------------------------------- schema (A1-002, A1-003)
def validate(cases):
    if not isinstance(cases, list) or [c.get('id') if isinstance(c, dict) else None for c in cases] != list(CASE_IDS):
        raise ValueError('report cases are missing, duplicated or out of order')
    for c in cases:
        cid = c['id']
        need = {'id', 'label', 'examiner', 'reviewer', 'evidence', 'sha256'}
        if set(c) != need:
            raise ValueError(f'case {cid}: fields must be exactly {sorted(need)}')
        if c['evidence'] != cid + '.png':
            raise ValueError(f'case {cid}: evidence must be {cid}.png')
        if not isinstance(c['sha256'], str) or not SHA256.fullmatch(c['sha256']):
            raise ValueError(f'case {cid}: sha256 must be 64 hex characters')
        fields = next(x['fields'] for x in SCENARIOS['cases'] if x['id'] == cid)
        for side in ('examiner', 'reviewer'):
            if not isinstance(c[side], dict) or set(c[side]) != set(fields):
                raise ValueError(f'case {cid}: {side} observations must cover {fields}')


# ---------------------------------------------------------------- judge (A5-001)
def judge(cases, folder):
    """Per field: examiner and reviewer readings, normalized, against the oracle (verdict.field_status)."""
    expected, out = oracle(), []
    for c in cases:
        rows, statuses = [], []
        for f in expected[c['id']]:
            ex, rv = normalize(f, c['examiner'][f]), normalize(f, c['reviewer'][f])
            exp = expected[c['id']][f]
            st = field_status(ex is not None and rv is not None, ex == rv, ex == exp, rv == exp)
            statuses.append(st)
            rows.append({'field': f, 'expected': exp, 'examiner': c['examiner'][f], 'reviewer': c['reviewer'][f], 'status': st})
        valid = evidence_ok(folder, c)
        out.append(case_result(c, case_status(statuses, valid), valid, rows))
    return out
