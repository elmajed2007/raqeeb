/* Raqeeb control room — the owner's design (raqeeb_audit_room_v0.7.html): BASEER (بصير, 01, inspector = examiner)
   and BURHAN (برهان, 02, auditor = independent reviewer). The design file is a scripted demo; here every stage,
   number, picture, hash and verdict comes from the real run (/api/run/<id>, /api/scenarios). Nothing is invented:
   a panel without data says it is waiting. Report text is inserted escaped. */
(() => {
'use strict';
const STAGES = [
  { k: 'plan', ar: 'التخطيط', en: 'PLANNING' }, { k: 'browse', ar: 'تصفّح المنصة', en: 'PLATFORM BROWSING' },
  { k: 'entry', ar: 'إدخال البيانات', en: 'DATA ENTRY' }, { k: 'test', ar: 'اختبار السيناريوهات', en: 'SCENARIO TESTING' },
  { k: 'recheck', ar: 'التحقق المستقل', en: 'INDEPENDENT RECHECK' }, { k: 'detect', ar: 'اكتشاف الأخطاء', en: 'ERROR DETECTION' },
  { k: 'evidence', ar: 'التحقق من الأدلة', en: 'EVIDENCE' }, { k: 'report', ar: 'التقرير النهائي', en: 'FINAL REPORT' }];
const FIELD_AR = { names: 'الأسماء', count: 'العدد', total: 'الإجمالي', validation: 'رسالة التحقق' };
const STEP_AR = { fill: 'إدخال', click: 'نقر زر الإضافة', reload: 'إعادة فتح الصفحة', python: 'خلية نموذج', inspect: 'فحص الصفحة قراءةً فقط' };
const ACTION_AR = { fill: 'يُدخل قيمة', click: 'ينقر زرًّا', reload: 'يعيد فتح الصفحة', python: 'ينفّذ خلية نموذج' };
const PAL = k => k === 'inspector'
  ? { shell: '#eef2f6', shellShade: '#b8c4d0', joint: '#2a3442', outline: '#121a24', visor: '#050b14', accent: '#22d3ee', accentDeep: '#06424f', alert: '#ff8a1f', pass: '#34d399' }
  : { shell: '#eef2f6', shellShade: '#b8c4d0', joint: '#2a3442', outline: '#121a24', visor: '#050b14', accent: '#ff8a1f', accentDeep: '#4a2208', alert: '#ff8a1f', pass: '#34d399' };
const $ = id => document.getElementById(id);
const esc = v => String(v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const fmtV = v => v == null ? 'غير متاح' : Array.isArray(v) ? (v.length ? v.join('، ') : '(لا شيء)') : v === '' ? '(فارغ)' : String(v);
const S = { view: null, scen: [], runId: null, frame: null, chosen: null, last: 0, key: '', moods: '', onStage: null, href: null, stage: null };

/* ---------------------------------------------------------------- state */
const failRows = () => S.view.result.review.filter(r => r.status !== 'pass');
const hasDefect = () => !!(S.view && S.view.state === 'done' && S.view.result.review.some(r => r.status === 'fail'));
function derive() {
  const v = S.view;
  if (!v) return { idx: -1, idle: true };
  const ev = v.events || [], last = ev[ev.length - 1] || {};
  if (v.state === 'error') return { idx: S.last, error: last.label || 'تعذّر التشغيل' };
  if (v.state === 'done') return { idx: S.chosen !== null ? S.chosen : (v.result.review.some(r => r.status !== 'pass') ? 5 : 7), done: true };
  let idx = 0;
  if (last.actor === 'reviewer' && last.label.startsWith('مطابقة')) idx = 5;
  else if ((v.live && v.live.actor === 'reviewer') || ev.some(e => e.actor === 'reviewer')) idx = 4;
  else if (v.live && v.live.actor === 'examiner') idx = v.live.action === 'fill' ? 2 : v.live.action === 'open' ? 1 : 3;
  else if (ev.some(e => e.actor === 'examiner')) idx = 1;
  S.last = idx;
  return { idx, running: true };
}
const plan = () => (S.view && S.view.plan) || (S.view && S.view.result && S.view.result.type ? S.view.result.cases.map(c => ({ id: c.id, label: c.label, fields: Object.keys(c.examiner) })) : S.scen);
const target = () => (S.view && (S.view.target || (S.view.result && S.view.result.target))) || '127.0.0.1 · /fixture';
const site = () => !!(S.view && ((S.view.result && S.view.result.type === 'site') || (!S.view.result && S.view.plan && S.view.plan[0] && S.view.plan[0].id === 'load')));
const recorded = actor => (S.view.events || []).filter(e => e.actor === actor && e.evidence).map(e => e.case);
const label = id => (plan().find(c => c.id === id) || {}).label || id;

/* ---------------------------------------------------------------- pieces */
const head = (ar, en, right) => `<div class="sh"><b>${esc(ar)}<small>${esc(en)}</small></b><span>${esc(right || '')}</span></div>`;
const ic = k => ({ p: '<span class="ic p">✓</span>', n: '<span class="ic n">✕</span>', r: '<span class="ic r">!</span>', w: '<span class="ic w"></span>' })[k] || `<span class="ic q">${esc(k)}</span>`;
const row = (code, text, right, cls) => `<div class="row${cls ? ' ' + cls : ''}"><code>${esc(code)}</code><span>${esc(text)}</span><span class="x">${right}</span></div>`;
const tag = (t, c) => `<span class="tag ${c}">${esc(t)}</span>`;
function browser(who) {
  const u = who === 'reviewer', live = S.view.live || {}, mine = live.actor === who && S.frame;
  return `<div class="br"><div class="bar"><i></i><i></i><i></i><span class="u">${esc(target())}</span><span class="who ${u ? 'u' : 'b'}">${u ? 'BROWSER B · BURHAN' : 'BROWSER A · BASEER'}</span></div>` +
    (mine ? `<img class="live" alt="آخر لقطة من متصفح ${u ? 'برهان' : 'بصير'}" src="${esc(S.frame)}">`
      : `<div class="wait">${u ? 'برهان يفتح متصفحًا مستقلًا…' : site() ? 'بصير يفتح الرابط…' : 'بصير يفتح المنصة الاصطناعية…'}<code>${esc(target())}</code></div>`) + '</div>';
}
function progress(actor) {
  const done = recorded(actor), live = S.view.live || {};
  return plan().map((c, i) => row(code(i), c.label,
    done.includes(c.id) ? tag('سُجّلت الملاحظة', actor === 'reviewer' ? 'u' : 'b') + ic('p')
      : live.actor === actor && live.case === c.id ? ic('w') : ic(String(i + 1)))).join('');
}
function suite() {
  const r = S.view.result;
  return r.review.map((x, i) => row(code(i), label(x.id),
    (x.status === 'fail' ? tag('تكرّر عند الطرفين', 'u') + ic('n') : x.status === 'review' ? tag('اختلف الطرفان', 'u') + ic('r') : ic('p')),
    x.status === 'pass' ? '' : 'f')).join('');
}
function defectCard() {
  const bad = failRows();
  if (!bad.length) {
    const n = S.view.result.review.length;
    if (site() || S.view.result.type === 'platform') return `<div class="card okc"><div class="hd">لا عيوب<code>NO DEFECTS</code></div><div class="bd"><label>الفحوص</label><div class="v pass">${n}/${n}</div><label>${site() ? 'بصير = برهان = القواعد' : 'بصير = برهان = القيم المرجعية'}</label><div>${site() ? 'كل الفحوص مطابقة' : 'كل الحالات مطابقة'}</div></div></div>`;
    const t = S.view.result.review.find(r => r.id === 'sum') || S.view.result.review[0];
    const f = t.fields.find(x => x.field === 'total') || t.fields[0];
    return `<div class="card okc"><div class="hd">لا عيوب<code>NO DEFECTS</code></div><div class="bd"><label>${esc(FIELD_AR[f.field] || f.field)}</label><div class="v pass">${esc(fmtV(f.expected))}</div><label>الفاحص = المراجع = المرجع</label><div>${n}/${n} متطابقة</div></div></div>`;
  }
  const b = bad[0], f = b.fields.find(x => 'examiner_ok' in x ? !(x.examiner_ok && x.reviewer_ok) : String(x.examiner) !== String(x.expected) || String(x.reviewer) !== String(x.expected)) || b.fields[0];
  const agree = b.status === 'fail', more = bad.length > 1 ? `<div class="more">وفي ${bad.length - 1} حالة أخرى: ${esc(bad.slice(1).map(x => label(x.id)).join('، '))}</div>` : '';
  return `<div class="card"><div class="hd">${agree ? 'عيب مؤكَّد' : 'يحتاج مراجعة'}<code>DEFECT · ${esc(b.id.toUpperCase())}</code></div><div class="bd">` +
    `<label>${site() ? 'الفحص' : 'الحقل'}</label><div class="fld">${esc(f.name || FIELD_AR[f.field] || f.field)}</div><label>${site() ? 'القاعدة' : 'المتوقع (المرجع)'}</label><div class="v pass">${esc(fmtV(f.expected))}</div>` +
    `<label>ما رآه بصير</label><div class="v bad">${esc(fmtV(f.examiner))}</div><label>ما رآه برهان</label><div class="v bad">${esc(fmtV(f.reviewer))}</div>` +
    `<div class="agree"><span>${agree ? 'تكرّر عند الطرفين' : 'اختلف الطرفان'}</span><code>${agree ? '2/2' : '1/2'}</code></div>${more}</div></div>`;
}

/* ---------------------------------------------------------------- panels */
const code = i => (site() ? 'CHK-0' : 'TC-0') + (i + 1);
const planRows = () => plan().map((c, i) => row(code(i), c.label, tag('بصير يُنفّذ', 'b') + tag('برهان يتحقق', 'u'))).join('');
function panel(d) {
  const n = plan().length;
  if (d.idle) return head('جاهز', 'READY', n ? n + ' سيناريوهات' : '') + `<div class="list">${planRows()}</div>`;
  if (d.error) return head('توقّف التشغيل', 'RUN STOPPED', '') + `<div class="wait err">${esc(d.error)}<code>راجع «⚙ الإعدادات» ثم أعد التشغيل</code></div>`;
  const k = STAGES[d.idx].k, r = S.view.result;
  if (k === 'plan') return head(site() ? 'خطة تدقيق الرابط' : 'خطة التدقيق', 'AUDIT PLAN', site() ? n + ' فحوص · ' + target() : n + ' سيناريوهات') + `<div class="list">${planRows()}</div>`;
  if (!d.done && ['browse', 'entry', 'test'].includes(k))
    return head(STAGES[d.idx].ar, STAGES[d.idx].en, 'متصفح A') + `<div class="split live">${browser('examiner')}<div class="list sm">${progress('examiner')}</div></div>`;
  if (!d.done && k === 'recheck')
    return head('برهان · المراجع', 'INDEPENDENT RECHECK', 'متصفح B') + `<div class="split live">${browser('reviewer')}<div class="list sm">${progress('reviewer')}</div></div>`;
  if (!d.done) return head('مطابقة الملاحظات', 'MATCHING', '') + '<div class="wait">برهان يطابق ملاحظتي الطرفين مع المرجع الحتمي وبصمات الأدلة…</div>';
  // after the run every stage is replayed from the signed report itself
  if (k === 'entry' && site()) return head(STAGES[d.idx].ar, STAGES[d.idx].en, 'لا تنطبق') + '<div class="wait">تدقيق الرابط قراءة فقط: لا إدخال بيانات ولا نقر ولا إرسال.</div>';
  if (['browse', 'entry', 'test', 'recheck'].includes(k)) {
    const who = k === 'recheck' ? 'reviewer' : 'examiner', acts = r.ledger.filter(l => l.actor === who);
    const list = (k === 'entry' ? acts.filter(a => a.step.action === 'fill') : k === 'test' ? acts.filter(a => a.step.action !== 'fill') : acts).slice(0, 12);
    return head(STAGES[d.idx].ar, STAGES[d.idx].en, `${list.length} من ${acts.length} إجراءً · سجل البوابة`) +
      `<div class="list">${list.map(a => row(a.act, `${label(a.case)} · ${a.step.label || (a.step.name ? 'نقر «' + a.step.name + '»' : a.step.url ? 'فتح ' + a.step.url : a.step.path ? 'فتح ' + a.step.path : a.step.user ? 'دخول بالحساب ' + a.step.user : STEP_AR[a.step.action] || a.step.action)}${a.step.value != null ? ' = ' + a.step.value : ''}`,
        tag(a.decision === 'allow' ? 'سمحت البوابة' : 'رفضت البوابة', who === 'reviewer' ? 'u' : 'b'))).join('')}</div>`;
  }
  if (k === 'detect') {
    const fails = r.review.filter(x => x.status === 'fail').length, passes = r.review.filter(x => x.status === 'pass').length;
    return head(site() ? 'نتائج الفحوص' : 'نتائج السيناريوهات', site() ? 'LINK CHECKS' : 'SCENARIO TEST SUITE', `نجح ${passes} · فشل ${fails}`) + `<div class="split"><div class="list">${suite()}</div>${defectCard()}</div>`;
  }
  if (k === 'evidence') {
    const ok = r.review.filter(x => x.evidence_valid).length;
    return head('سلسلة الأدلة', 'EVIDENCE CHAIN', `سليمة ${ok} من ${r.review.length}`) + '<div class="list">' +
      r.cases.map((c, i) => row(`E-0${i + 1}`, label(c.id), `<code title="${esc(c.sha256)}">${esc(c.evidence)} · sha256 ${esc(c.sha256.slice(0, 12))}…</code>${ic(r.review[i].evidence_valid ? 'p' : 'n')}`)).join('') +
      `<div class="row sig">${ic('p')}<span>التقرير موقّع · ${esc(r.integrity.alg)}</span><span class="x"><code title="${esc(r.integrity.mac)}">${esc(r.integrity.mac.slice(0, 16))}…</code></span></div></div>`;
  }
  const p = r.review.filter(x => x.status === 'pass').length, f = r.review.filter(x => x.status === 'fail').length, q = r.review.length - p - f;
  const dur = ((Date.parse(r.finished_at) - Date.parse(r.started_at)) / 1000).toFixed(1), no = r.status !== 'pass';
  return head('التقرير النهائي', 'FINAL REPORT', 'الإصدار ' + r.version) +
    `<div class="verdict${no ? ' no' : ''}"><b>${esc(r.status_label)}</b><small>${r.status === 'pass' ? 'MEETS EXPECTATIONS' : r.status === 'fail' ? 'DOES NOT MEET EXPECTATIONS' : 'NEEDS REVIEW'}</small></div>` +
    `<div class="kp"><div><label>نجح</label><b>${p}</b></div><div><label>فشل</label><b class="${f ? 'bad' : ''}">${f}</b></div><div><label>يحتاج مراجعة</label><b>${q}</b></div><div><label>المدة (ث)</label><b>${dur}</b></div></div>` +
    `<div class="meta"><div>بصير (الفاحص): ${esc(r.examiner)}</div><div>برهان (المراجع): ${esc(r.reviewer)}</div><div class="g">موقّع ${esc(r.integrity.alg)} · الأدلة والسجل داخل التقرير</div></div>` +
    (S.href ? `<a class="dl" href="${esc(S.href)}" download="raqeeb-report.json">⬇ تنزيل التقرير (JSON)</a>` : '');
}

/* ---------------------------------------------------------------- the rest of the room */
function stats() {
  const v = S.view, n = plan().length;
  let L;
  if (v && v.state === 'done') {
    const r = v.result, de = r.review.filter(x => x.status === 'fail').length;
    // A4-003: count evidence images, not the checks that share one image
    const imgs = new Map(r.cases.map((c, i) => [c.sha256, r.review[i].evidence_valid]));
    L = [[site() ? 'الفحوص' : 'السيناريوهات', site() ? 'CHECKS' : 'SCENARIOS', `${n}/${n}`], ['الإجراءات', 'ACTIONS', r.ledger.length], ['الحقول المرصودة', 'FIELDS', r.review.reduce((a, x) => a + x.fields.length, 0)],
      ['العيوب', 'DEFECTS', de, de > 0], [site() ? 'صور الأدلة' : 'الأدلة الموثّقة', 'EVIDENCE', `${[...imgs.values()].filter(Boolean).length}/${imgs.size}`]];
  } else {
    const obs = v ? recorded('examiner') : [];
    L = [[site() ? 'الفحوص' : 'السيناريوهات', site() ? 'CHECKS' : 'SCENARIOS', `${obs.length}/${n || '—'}`], ['الإجراءات', 'ACTIONS', v && v.live ? v.live.seq : 0],
      ['الحقول المرصودة', 'FIELDS', plan().filter(c => obs.includes(c.id)).reduce((a, c) => a + c.fields.length, 0)], ['العيوب', 'DEFECTS', '—'], ['الأدلة', 'EVIDENCE', obs.length]];
  }
  $('stats').innerHTML = L.map(x => `<div class="stat${x[3] ? ' o' : ''}"><label>${x[0]}</label><small>${x[1]}</small><b>${esc(x[2])}</b></div>`).join('');
}
function moodsFor(d) {
  if (d.idle) return ['idle', 'idle'];
  if (d.error) return ['alert', 'alert'];
  const fail = hasDefect(), done = S.view.state === 'done';
  return { plan: ['thinking', 'thinking'], browse: ['browsing', 'idle'], entry: ['typing', 'browsing'], test: ['testing', 'testing'],
    recheck: ['idle', S.view.live && S.view.live.action === 'fill' && !done ? 'typing' : 'browsing'],
    detect: done ? (fail ? ['alert', 'alert'] : ['success', 'success']) : ['idle', 'thinking'],
    evidence: ['evidence', 'evidence'], report: fail ? ['thinking', 'evidence'] : ['success', 'success'] }[STAGES[d.idx].k];
}
function statuses(d) {
  if (d.idle) return ['في الانتظار', 'في الانتظار'];
  if (d.error) return ['توقّف', 'توقّف'];
  const live = S.view.live || {}, done = S.view.state === 'done', lb = live.case && !done ? ' · ' + label(live.case) : '', fail = hasDefect();
  return { plan: ['يقرأ خطة السيناريوهات', 'يحمّل قواعد المرجع'], browse: [site() ? 'يفتح الرابط' : 'يتصفّح المنصة', 'يراقب'],
    entry: [(done ? 'أدخل البيانات' : ACTION_AR[live.action] || 'يُدخل البيانات') + lb, 'يراقب الإدخال'],
    test: [(done ? (site() ? 'فحص الصفحة' : 'اختبر السيناريوهات') : site() ? 'يفحص الصفحة قراءةً فقط' : ACTION_AR[live.action] || 'يختبر') + lb, 'يتابع'],
    recheck: ['أنهى دوره', (done ? 'أعاد التنفيذ مستقلًا' : 'يعيد التنفيذ مستقلًا') + (live.actor === 'reviewer' ? lb : '')],
    detect: done ? (fail ? ['لاحظ قيمة مخالفة', 'رصد عيبًا مؤكَّدًا'] : ['لم يلاحظ مخالفات', 'لم يرصد عيوبًا']) : ['أنهى دوره', 'يطابق مع المرجع'],
    evidence: ['قدّم الصور والبصمات', 'تحقق من البصمات والتوقيع'], report: ['اكتملت المهمة', 'وقّع التقرير'] }[STAGES[d.idx].k];
}
function beam(w) {
  const st = $('roomstage').getBoundingClientRect(), sc = $('screen').getBoundingClientRect(), narrow = innerWidth < 760;
  ['B', 'U'].forEach(k => {
    const p = $('beam' + k);
    if (narrow || w !== k.toLowerCase()) { p.setAttribute('points', ''); return; }
    const bot = $('bot' + k).getBoundingClientRect(), ex = bot.left + bot.width / 2 - st.left, ey = bot.top + bot.height * (138 / 460) - st.top;
    const edge = k === 'B' ? sc.right - st.left : sc.left - st.left; // RTL: BASEER stands to the right of the screen
    p.setAttribute('points', `${ex},${ey} ${edge},${sc.top - st.top + 30} ${edge},${sc.top - st.top + sc.height * .62}`);
  });
}
function clock() {
  const v = S.view, ev = (v && v.events) || [];
  let s = 0;
  if (v && v.state === 'done') s = (Date.parse(v.result.finished_at) - Date.parse(v.result.started_at)) / 1000;
  else if (ev.length) s = Math.max(0, ((v.state === 'running' ? Date.now() : Date.parse(ev[ev.length - 1].at)) - Date.parse(ev[0].at)) / 1000);
  $('clock').textContent = `T+${String(Math.floor(s / 60)).padStart(2, '0')}:${(s % 60 < 10 ? '0' : '') + (s % 60).toFixed(1)}`;
}
function render() {
  const d = derive(), running = !!d.running, st = d.idle ? null : STAGES[d.idx];
  const verdictStage = st && S.view.state === 'done' && (st.k === 'detect' || st.k === 'report');
  const color = d.error ? 'o' : verdictStage ? (S.view.result.status !== 'pass' ? 'o' : 'g') : '';
  $('stEn').textContent = d.idle ? 'READY' : `${String(d.idx + 1).padStart(2, '0')}  ·  ${d.error ? 'RUN STOPPED' : st.en}`;
  $('stEn').className = 'en ' + color;
  $('stAr').textContent = d.idle ? 'جاهز للتشغيل' : d.error ? 'توقّف التشغيل' : site() && st.k === 'test' ? 'فحص الصفحة' : st.ar;
  $('clk').classList.toggle('live', running);
  $('clkS').textContent = running ? 'LIVE · 2 AGENTS' : d.error ? 'RUN STOPPED' : d.done ? 'RUN COMPLETE' : 'STANDBY · 2 AGENTS';
  const key = JSON.stringify([d.idx, !!d.done, d.error || '', S.frame, S.view && (S.view.events || []).length, S.view && S.view.live && S.view.live.seq, S.scen.length, S.href]);
  if (key !== S.key) { S.key = key; $('panel').innerHTML = panel(d); stats(); }
  const m = moodsFor(d);
  if (m.join() !== S.moods) {
    S.moods = m.join();
    $('botB').innerHTML = robotMarkup({ role: 'inspector', mood: m[0], uid: 'B' + m[0], pal: PAL('inspector') });
    $('botU').innerHTML = robotMarkup({ role: 'auditor', mood: m[1], uid: 'U' + m[1], pal: PAL('auditor') });
    if ($('avB')) $('avB').innerHTML = robotMarkup({ role: 'inspector', variant: 'avatar', mood: m[0], uid: 'aB' + m[0], pal: PAL('inspector') });
    if ($('avU')) $('avU').innerHTML = robotMarkup({ role: 'auditor', variant: 'avatar', mood: m[1], uid: 'aU' + m[1], pal: PAL('auditor') });
  }
  const sx = statuses(d);
  for (const [id, t] of [['psB', sx[0]], ['dcB', sx[0]], ['psU', sx[1]], ['dcU', sx[1]]]) if ($(id) && $(id).textContent !== t) $(id).textContent = t;
  const actor = running ? (S.view.live && S.view.live.actor) || (d.idx >= 4 ? 'reviewer' : 'examiner') : null;
  $('agB').classList.toggle('act', actor === 'examiner'); $('agU').classList.toggle('act', actor === 'reviewer');
  beam(d.idle || d.error ? null : ['browse', 'entry', 'test'].includes(st.k) ? 'b' : ['recheck', 'detect', 'evidence'].includes(st.k) ? 'u' : null);
  clock();
  const sk = d.idx + '|' + !!d.done + '|' + !!d.error;
  if (S.onStage && sk + site() !== S.stage) { S.stage = sk + site(); S.onStage(d, color === 'o', site()); }
}

window.Room = {
  STAGES,
  init(onStage) {
    S.onStage = onStage;
    fetch('/api/scenarios').then(r => r.json()).then(j => { S.scen = j.cases; S.key = ''; render(); }).catch(() => {});
    addEventListener('resize', render);
    setInterval(() => { if (S.view && S.view.state === 'running') clock(); }, 100);
    render();
  },
  update(view, runId, href) { if (runId !== S.runId) { S.runId = runId; S.chosen = null; S.last = 0; S.frame = null; } S.view = view; S.href = href || null; render(); },
  frame(url) { S.frame = url; render(); },
  choose(i) { S.chosen = i; render(); },
  reset() { S.view = null; S.runId = null; S.chosen = null; S.frame = null; S.stage = null; render(); },
};
})();
