"""Audit history (0.12): every run on disk, verified and summarized, for the reports dashboard.

A report only counts once its signature verifies and it is re-judged from its own observations (modes.load_verified);
one that does not verify is listed as «tampered», never with its stored verdict. A stopped run (error.json) is
listed with its reason. Summaries are cached per run folder (each file's name, size, mtime), so the dashboard stays fast.
"""
import csv, io, json, re, threading
from datetime import datetime
from pathlib import Path

from verdict import CASE_LABEL, RUN_LABEL, overall

RID = re.compile(r'[0-9a-f]{32}')
MAX_RUNS = 2000
TYPE_LABEL = {'fixture': 'المثال المدمج', 'site': 'رابط', 'platform': 'منصة'}
STATUS_LABEL = {**RUN_LABEL, 'error': 'توقّف قبل الحكم', 'tampered': 'لا يُتحقق من توقيعه'}
_cache, _lock = {}, threading.Lock()


def _seconds(a, b):
    try:
        return round((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds(), 1)
    except (TypeError, ValueError):
        return None


def _name(body, kind):
    if kind == 'platform':
        return body.get('platform_name') or body.get('platform') or 'منصة'
    if kind == 'site':
        return body.get('target') or 'رابط'
    return 'المثال المدمج · ' + ('حالة الخلل' if body.get('mode') == 'fault' else 'الحالة السليمة')


def _summarize(folder):
    from modes import load_verified
    from signing import algorithm
    rep, err = folder / 'report.json', folder / 'error.json'
    if rep.is_file():
        base = {'id': folder.name, 'file': 'report.json'}
        try:
            body, review = load_verified(rep)
        except (ValueError, OSError) as e:  # never shown with its stored verdict
            raw = {}
            try:
                raw = json.loads(rep.read_text(encoding='utf-8'))
            except (ValueError, OSError):
                pass
            kind = raw.get('type', 'fixture') if isinstance(raw, dict) else 'fixture'
            return {**base, 'type': kind, 'type_label': TYPE_LABEL.get(kind, kind), 'status': 'tampered',
                    'status_label': STATUS_LABEL['tampered'], 'name': _name(raw if isinstance(raw, dict) else {}, kind),
                    'started_at': raw.get('started_at') if isinstance(raw, dict) else None, 'problem': str(e)[:200]}
        kind = body.get('type', 'fixture')
        code, label = overall(review)
        fields = [f for r in review for f in r['fields']]
        ledger = body.get('ledger') or []
        return {**base, 'type': kind, 'type_label': TYPE_LABEL.get(kind, kind), 'name': _name(body, kind),
                'target': body.get('target'), 'mode': body.get('mode'), 'version': body.get('version'),
                'status': code, 'status_label': label, 'started_at': body.get('started_at'),
                'finished_at': body.get('finished_at'), 'seconds': _seconds(body.get('started_at'), body.get('finished_at')),
                'cases': len(review), 'passed': sum(r['status'] == 'pass' for r in review),
                'failed': sum(r['status'] == 'fail' for r in review), 'review': sum(r['status'] == 'review' for r in review),
                'defects': sum(f.get('status') == 'fail' for f in fields),
                'independent': any(f.get('channel', 'ui') != 'ui' for f in fields),
                'evidence_ok': all(r['evidence_valid'] for r in review), 'denied': sum(e.get('decision') == 'deny' for e in ledger),
                'writes_confirmed': bool(body.get('writes_confirmed')), 'signature': algorithm(rep)}
    if err.is_file():
        from signing import verify
        try:
            body = verify(json.loads(err.read_text(encoding='utf-8')), folder.parent)
        except (ValueError, OSError) as e:
            return {'id': folder.name, 'file': 'error.json', 'type': 'fixture', 'type_label': '—', 'status': 'tampered',
                    'status_label': STATUS_LABEL['tampered'], 'name': '—', 'started_at': None, 'problem': str(e)[:200]}
        kind = body.get('type', 'fixture')
        return {'id': folder.name, 'file': 'error.json', 'type': kind, 'type_label': TYPE_LABEL.get(kind, kind),
                'name': body.get('target') or TYPE_LABEL.get(kind, kind), 'target': body.get('target'), 'status': 'error', 'status_label': STATUS_LABEL['error'],
                'message': body.get('message'), 'started_at': body.get('started_at'), 'finished_at': body.get('finished_at'),
                'seconds': _seconds(body.get('started_at'), body.get('finished_at')), 'signature': 'Ed25519'}
    return None


def summary(folder):
    files = [p for p in (folder / 'report.json', folder / 'error.json') if p.is_file()]
    if not files:
        return None
    # every file of the run, evidence included: a replaced picture must change the verdict at once
    key = tuple(sorted((p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in folder.iterdir() if p.is_file()))
    with _lock:
        hit = _cache.get(folder)
        if hit and hit[0] == key:
            return hit[1]
    out = _summarize(folder)
    with _lock:
        _cache[folder] = (key, out)
    return out


def runs(reports):
    reports = Path(reports)
    if not reports.is_dir():
        return []
    folders = [p for p in reports.iterdir() if p.is_dir() and RID.fullmatch(p.name)]
    folders.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    out = [s for s in (summary(p) for p in folders[:MAX_RUNS]) if s]
    out.sort(key=lambda s: s.get('started_at') or '', reverse=True)
    return out


def detail(reports, rid):
    """Everything the per-run report page shows, from the verified report (re-judged), or the stopped-run record."""
    from modes import load_verified
    folder = Path(reports) / rid
    s = summary(folder) if RID.fullmatch(rid) else None
    if not s:
        return None
    if s['status'] == 'tampered':
        return {'summary': s}
    if s['status'] == 'error':
        from signing import verify
        body = verify(json.loads((folder / 'error.json').read_text(encoding='utf-8')), folder.parent)
        return {'summary': s, 'events': body.get('events', []), 'ledger': body.get('ledger', [])}
    body, review = load_verified(folder / 'report.json')
    seal = json.loads((folder / 'report.json').read_text(encoding='utf-8')).get('integrity', {})
    labels = {c['id']: c.get('label', c['id']) for c in body['cases']}
    for r in review:
        r['case_label'] = labels.get(r['id'], r['id'])
        r['status_label'] = CASE_LABEL[r['status']]
    return {'summary': s, 'review': review, 'events': body.get('events', []), 'ledger': body.get('ledger', []),
            'environment': body.get('environment'), 'examiner': body.get('examiner'), 'reviewer': body.get('reviewer'),
            'key': seal.get('key')}


CSV_COLUMNS = [('id', 'run'), ('started_at', 'started_at'), ('type_label', 'type'), ('name', 'target'),
               ('status_label', 'verdict'), ('cases', 'cases'), ('passed', 'passed'), ('failed', 'failed'),
               ('review', 'needs_review'), ('defects', 'confirmed_defects'), ('seconds', 'seconds'),
               ('independent', 'independent_channel'), ('signature', 'signature')]


def to_csv(items):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([h for _, h in CSV_COLUMNS])
    for s in items:  # a cell starting with = + - @ is a formula in a spreadsheet: neutralize it
        w.writerow(["'" + v if isinstance(v, str) and v[:1] in '=+-@' else v
                    for v in (s.get(k, '') for k, _ in CSV_COLUMNS)])
    return '﻿' + buf.getvalue()  # BOM: Excel opens Arabic UTF-8 correctly
