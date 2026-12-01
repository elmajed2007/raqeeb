"""Audit report in the structure of the «rigorous-system-audit» skill (0.9), built from a signed Raqeeb report.

The signed report is verified and re-judged first (modes.load_verified); nothing here changes a verdict. Raqeeb sees
a platform from a browser, so axes that need the source code (A1 software, A6 theory, A7 architecture) and the
platform's internals (database, permissions) are marked UNVERIFIED with that reason — never PASS.
"""
from pathlib import Path

from modes import load_verified
from signing import algorithm
from verdict import same

AXES = {'A1': 'البرمجي', 'A2': 'التقني', 'A3': 'المعرفي', 'A4': 'التطبيقي', 'A5': 'العملي', 'A6': 'النظري',
        'A7': 'المعماري', 'A8': 'التصميمي'}
NEEDS_CODE = {'A1': 'يحتاج الكود المصدري والاختبارات', 'A6': 'يحتاج المراجع النظرية وقواعد العمل المكتوبة',
              'A7': 'يحتاج الكود وقرارات المعمارية'}
# link-audit checks -> (axis, severity when both browsers confirm the problem, defect type)
SITE_MAP = {'load': ('A5', 'P1', 'تعطل وظيفة'), 'errors': ('A2', 'P2', 'أخطاء وعيوب'), 'network': ('A2', 'P2', 'ضعف اعتمادية'),
            'structure': ('A8', 'P3', 'عدم اتساق'), 'direction': ('A8', 'P3', 'عدم مطابقة'), 'a11y': ('A8', 'P3', 'قصور وظيفي'),
            'security': ('A2', 'P2', 'مخاطر'), 'speed': ('A2', 'P3', 'ضعف أداء وكفاءة')}
STATUS = {'pass': 'PASS', 'fail': 'FAIL', 'review': 'PARTIAL'}


def _cell(v):
    if v is None:
        return 'غير متاح'
    if isinstance(v, list):
        v = '، '.join(map(str, v)) or '(لا شيء)'
    return str(v).replace('|', '¦').replace('\n', ' ') or '(فارغ)'


def _seen(f):
    """How the two readings stood: agreed, or — through an independent channel — both missed the reference."""
    if f.get('channel', 'ui') != 'ui' and not same(f['examiner'], f['reviewer']):
        return f"عرضت الواجهة «{_cell(f['examiner'])}» وخُزّن في المنصة «{_cell(f['reviewer'])}»"
    return f"رأى الطرفان «{_cell(f['examiner'])}»"


def _items(body, review):
    """One row per case: (id, label, axis, severity-if-confirmed, defect type)."""
    kind = body.get('type', 'fixture')
    out = []
    for c, r in zip(body['cases'], review, strict=True):
        if kind == 'site':
            axis, sev, dtype = SITE_MAP[c['id']]
        elif kind == 'platform':
            axis, sev, dtype = ('A5', 'P1', 'تعطل وظيفة') if c['id'] == 'signin' else ('A3', 'P1', 'فرق المتوقع↔الفعلي')
        else:
            axis, sev, dtype = 'A4', 'P1', 'فرق المتوقع↔الفعلي'
        out.append((c, r, axis, sev, dtype))
    return out


def build(report_path):
    body, review = load_verified(report_path)
    kind = body.get('type', 'fixture')
    target = body.get('target') or 'المنصة الاصطناعية المدمجة'
    items = _items(body, review)
    findings, crosses = [], []
    for c, r, axis, sev, dtype in items:
        for f in r['fields']:  # each field carries the judge's own status (verdict.field_status)
            if f['status'] == 'pass':
                continue
            name = f.get('name') or f['field']
            if f['status'] == 'review':
                crosses.append((c, f, name))
                continue
            findings.append({'axis': axis, 'sev': sev, 'type': dtype, 'case': c, 'field': f, 'name': name,
                             'status': 'INDEPENDENTLY-CONFIRMED' if r['evidence_valid'] else 'SUSPECTED'})
        if not r['evidence_valid']:
            crosses.append((c, {'field': 'evidence', 'examiner': '—', 'reviewer': '—', 'expected': '—'}, 'بصمة صورة الدليل لا تطابق'))
    order = {'P0': 0, 'P1': 1, 'P2': 2, 'P3': 3, 'P4': 4}
    findings.sort(key=lambda x: order[x['sev']])
    counters = {}
    for x in findings:
        counters[x['axis']] = counters.get(x['axis'], 0) + 1
        x['ref'] = f"{x['axis']}-{counters[x['axis']]:03d}"

    matrix = []
    for c, r, axis, _, _ in items:
        matrix.append((c['id'], c['label'], {a: (STATUS[r['status']] if a == axis else
                                                 'UNVERIFIED' if a in NEEDS_CODE else 'N/A') for a in AXES}))
    applicable = sum(1 for _, _, row in matrix for v in row.values() if v != 'N/A')
    checked = sum(1 if v in ('PASS', 'FAIL') else .5 if v == 'PARTIAL' else 0 for _, _, row in matrix for v in row.values())
    p0p1 = [x for x in findings if x['sev'] in ('P0', 'P1')]
    coverage = checked / applicable if applicable else 0
    if p0p1:
        verdict = f'غير جاهز — {len(p0p1)} ملاحظة P0/P1 مؤكَّدة من الطرفين'
    elif crosses or coverage < .9:
        verdict = 'جاهز بشروط — ' + ('اختلافات بين المتصفحين تحتاج مراجعة؛ ' if crosses else '') + \
                  ('محاور A1/A6/A7 غير متحقق منها من المتصفح' if coverage < .9 else '')
    else:
        verdict = 'جاهز (ضمن ما يُرى من المتصفح)'

    L = [f"# تقرير التدقيق — {target}", '',
         f"رقيب {body['version']} · تشغيل `{body['run']}` · {body['started_at'][:10]} · التقرير الموقّع تحقّق توقيعه ({algorithm(report_path)}) "
         'وأُعيد الحكم فيه قبل كتابة هذه الصفحة', '',
         '## 1. الملخص التنفيذي', '', f'**حكم الجاهزية: {verdict}.**', '',
         f"حكم رقيب على التشغيل: {body['status_label']}. التغطية {checked:g} / {applicable} = {coverage:.0%}.", '']
    if findings:
        L += ['| # | الخطر | المعرّف | الخطورة |', '| --- | --- | --- | --- |']
        for i, x in enumerate(findings[:5], 1):
            L.append(f"| {i} | {x['case']['label']}: {_cell(x['name'])} | {x['ref']} | {x['sev']} |")
        L.append('')
    L += ['## 2. ميثاق التدقيق', '', '| البند | القيمة |', '| --- | --- |',
          f'| النظام | {_cell(body.get("platform_name") or target)} |', f'| العنوان | {_cell(target)} |',
          '| النطاق | ما يُرى من المتصفح بحساب المستخدم: الوظائف والبيانات والواجهة |',
          '| المراجع | ' + ('ملف المنصة وقيمه المرجعية' if kind == 'platform' else 'قواعد فحص الرابط (ADR-002)' if kind == 'site'
                              else 'scenarios.json والمرجع الحتمي') + ' |',
          '| العمق | FULL للحالات المعرّفة |', '| عتبة التغطية | 90% |', '| P1 المسموح | صفر |',
          f"| التحقق المستقل | برهان: {_cell(body.get('reviewer'))} |",
          f"| الكتابة في المنصة | {'أكّدها المستخدم لهذا التشغيل' if body.get('writes_confirmed') else 'لا'} |", '',
          '## 3. الجرد ومصفوفة الانطباق', '', '| الحالة | ' + ' | '.join(AXES) + ' |', '| --- |' + ' --- |' * len(AXES)]
    for _cid, label, row in matrix:
        L.append(f'| {_cell(label)} | ' + ' | '.join(row.values()) + ' |')
    L += ['', f'التغطية = {checked:g} / {applicable} خانة منطبقة. خانات A1 و A6 و A7 تُحسب في المقام ولا تُفحص من المتصفح.', '',
          '## 4. المنهجية والأدوات', '',
          f"- بصير (الفاحص): {_cell(body.get('examiner'))}", f"- برهان (المراجع): {_cell(body.get('reviewer'))}",
          '- كل إجراء مرّ ببوابة السياسات وسُجّل؛ الحكم حتمي ويُعاد احتسابه من التقرير الموقّع.', '',
          '## 5. نتائج المحاور', '']
    for a, name in AXES.items():
        rows = [(c, r) for c, r, axis, _, _ in items if axis == a]
        if a in NEEDS_CODE:
            L.append(f'- **{a} {name}:** UNVERIFIED — {NEEDS_CODE[a]}.')
        elif rows:
            fails = sum(1 for _, r in rows if r['status'] != 'pass')
            L.append(f'- **{a} {name}:** {len(rows) - fails} من {len(rows)} سليمة.')
        else:
            L.append(f'- **{a} {name}:** لا حالات في هذا التشغيل.')
    L += ['', '## 6. التدقيق المتقاطع (بصير ↔ برهان)', '']
    if crosses:
        for i, (c, f, name) in enumerate(crosses, 1):
            L.append(f"- **X-{i:03d}** {c['label']} — {_cell(name)}: بصير «{_cell(f['examiner'])}» وبرهان «{_cell(f['reviewer'])}». "
                     'الحالة SUSPECTED حتى يتفقا.')
    else:
        L.append('لا اختلاف بين المتصفحين في أي قراءة.')
    L += ['', '## 7. سجل الملاحظات', '']
    if findings:
        L += ['| المعرّف | الخطورة | المحور | المكون والموقع | نوع الخلل | الوصف | الدليل | السبب الجذري | الحل المقترح | معيار القبول | الحالة |',
              '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
        for x in findings:
            c, f = x['case'], x['field']
            L.append(f"| {x['ref']} | {x['sev']} | {x['axis']} | {_cell(c['label'])} | {x['type']} | "
                     f"{_cell(x['name'])}: المتوقع «{_cell(f['expected'])}» و{_seen(f)} | "
                     f"`{c['evidence']}` sha256 {c['sha256'][:12]}… | لا يُحدَّد من المتصفح؛ يحتاج فحص الكود | "
                     f"تصحيح منطق «{_cell(x['name'])}» في المنصة | إعادة تشغيل رقيب: الحالة تنجح ويتفق الطرفان | {x['status']} |")
    else:
        L.append('لا ملاحظات مؤكَّدة.')
    L += ['', '## 8. مصفوفة التتبع', '', '| الحالة | الحقل | المتوقع | بصير | برهان | النتيجة |', '| --- | --- | --- | --- | --- | --- |']
    for c, r, *_ in items:
        for f in r['fields']:
            L.append(f"| {_cell(c['label'])} | {_cell(f.get('name') or f['field'])} | {_cell(f['expected'])} | "
                     f"{_cell(f['examiner'])} | {_cell(f['reviewer'])} | {r['label']} |")
    sev_count = {s: sum(1 for x in findings if x['sev'] == s) for s in order}
    L += ['', '## 9. التقييم النهائي', '', '| المؤشر | القيمة |', '| --- | --- |',
          f'| تغطية التدقيق | {checked:g} / {applicable} = {coverage:.0%} |',
          f"| الحالات السليمة | {sum(1 for r in review if r['status'] == 'pass')} / {len(review)} |",
          f"| الأدلة السليمة | {sum(1 for r in review if r['evidence_valid'])} / {len(review)} |",
          '| الملاحظات | ' + '، '.join(f'{k}: {v}' for k, v in sev_count.items()) + ' |',
          f'| اختلافات المتصفحين | {len(crosses)} |', '',
          '## 10. غير المتحقق منه', '']
    L += [f'- {a} {AXES[a]}: {why}.' for a, why in NEEDS_CODE.items()]
    rpc = any(f.get('channel', 'ui') != 'ui' for r in review for f in r['fields'])
    L += [('- A2 الداخلي: قرأ برهان البيانات المخزّنة للحقول المذكورة في ملف المنصة فقط؛ الصلاحيات والقيود والنسخ الاحتياطي لا تُرى.'
           if rpc else '- A2 الداخلي (قاعدة البيانات، الصلاحيات، النسخ الاحتياطي): لا يُرى من المتصفح.'), '',
          '## 11. التحقق المستقل', '',
          ('برهان قرأ البيانات المخزّنة عبر واجهة المنصة البرمجية (للقراءة فقط)، وقرأ بصير الواجهة؛ لا يشتركان في طريقة قراءة. '
           if any(f.get('channel', 'ui') != 'ui' for r in review for f in r['fields']) else
           'برهان أعاد القراءة في متصفح منفصل بجلسة مستقلة، دون أن يرى قراءات بصير. ') +
          'كل ملاحظة في السجل أكّدها الطرفان؛ وما اختلفا فيه دون حسم في القسم 6.', '', '## 12. خطة المعالجة', '']
    for i, s in enumerate(('P0', 'P1', 'P2', 'P3', 'P4'), 1):
        refs = [x['ref'] for x in findings if x['sev'] == s]
        if refs:
            L.append(f'{i}. **{s}:** ' + '، '.join(refs))
    if crosses:
        L.append('- قبل ذلك: حسم اختلافات القسم 6 بإعادة التشغيل.')
    L += ['', '## 13. بوابة الاعتماد', '', '**لن يُنفَّذ أي تعديل قبل اعتماد هذا التقرير وخطة المعالجة.**', '']
    return '\n'.join(L)


def write(report_path):
    path = Path(report_path).parent / 'audit.md'
    path.write_text(build(report_path), encoding='utf-8')
    return path
