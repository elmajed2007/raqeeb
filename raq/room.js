/* Raqeeb control room — the owner's "AI Agents Control Room" design (src/scene.js), ported from a 20 s timed scene
   to a live, data-driven view. Nothing here is invented: the stage, every number, the wall screen and each robot's pose
   come from the real run (/api/run/<id>, /api/scenarios). Arabic-first: the room is mirrored (inspector 01 on the
   right, reading order right-to-left). Canvas 1920×960; the stage bar and controls are HTML for keyboard/screen readers. */
(() => {
'use strict';
const W = 1920, H = 960;
const C = { bg0: '#040D1E', bg1: '#071731', navy: '#0B1F3A', navy2: '#102A4C', line: '#1D4377', teal: '#14C3B0',
  tealL: '#5EEAD4', orange: '#FF7A1A', orangeL: '#FFB067', white: '#F4F8FC', mute: '#8EA6C6', dim: '#4F6B92', red: '#FF5A4E' };
const F = { sans: '"Inter","IBM Plex Sans Arabic",system-ui,sans-serif', mono: '"JetBrains Mono",monospace',
  ar: '"IBM Plex Sans Arabic","Inter",sans-serif' };
const STAGES = [
  { k: 'plan', ar: 'التخطيط', en: 'PLANNING' }, { k: 'browse', ar: 'تصفّح المنصة', en: 'BROWSING' },
  { k: 'entry', ar: 'إدخال البيانات', en: 'DATA ENTRY' }, { k: 'test', ar: 'اختبار السيناريوهات', en: 'SCENARIO TESTING' },
  { k: 'recheck', ar: 'التحقق المستقل', en: 'INDEPENDENT RECHECK' }, { k: 'detect', ar: 'اكتشاف الأخطاء', en: 'ERROR DETECTION' },
  { k: 'evidence', ar: 'التحقق من الأدلة', en: 'EVIDENCE' }, { k: 'report', ar: 'التقرير النهائي', en: 'FINAL REPORT' }];
const FIELD_AR = { names: 'الأسماء', count: 'العدد', total: 'الإجمالي', validation: 'رسالة التحقق' };
const ACTION_AR = { fill: 'يُدخل قيمة', click: 'ينقر زرًّا', reload: 'يعيد تحميل الصفحة', python: 'ينفّذ خلية نموذج' };
// Mirrored for RTL: the inspector (examiner, 01) acts first and stands on the right; the auditor (reviewer, 02) on the left.
const SCR = { x: 560, y: 168, w: 800, h: 486 };
const A1 = { x: 1620, y: 410, dir: -1, col: C.teal, colL: C.tealL, id: '01', name: 'Platform Inspector', ar: 'مفتش المنصة' };
const A2 = { x: 300, y: 410, dir: 1, col: C.orange, colL: C.orangeL, id: '02', name: 'Quality Auditor', ar: 'مدقق الجودة' };

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const hash = n => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
const eout = k => 1 - Math.pow(1 - k, 3);
let ctx, canvas, reduce = false;

function rr(x, y, w, h, r) { r = Math.min(r, w / 2, h / 2); ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r); ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath(); }
function txt(s, x, y, o = {}) {
  ctx.save(); ctx.font = `${o.w || 600} ${o.size || 20}px ${o.font || F.sans}`; ctx.fillStyle = o.color || C.white;
  ctx.textAlign = o.align || 'left'; ctx.textBaseline = o.base || 'middle'; if (o.alpha !== undefined) ctx.globalAlpha *= o.alpha;
  if (o.ls) ctx.letterSpacing = o.ls + 'px'; ctx.direction = o.rtl ? 'rtl' : 'ltr';
  if (o.glow) { ctx.shadowColor = o.glow; ctx.shadowBlur = o.glowB || 14; }
  if (o.max) { let t = String(s); while (ctx.measureText(t).width > o.max && t.length > 1) t = t.slice(0, -2) + '…'; s = t; }
  ctx.fillText(s, x, y); ctx.restore(); }
const ar = (s, x, y, o = {}) => txt(s, x, y, { font: F.ar, rtl: true, align: 'right', ...o });
function glowDot(x, y, r, col, a = 1) { ctx.save(); ctx.globalAlpha *= a; const g = ctx.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, col); g.addColorStop(1, 'rgba(0,0,0,0)'); ctx.fillStyle = g; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill(); ctx.restore(); }
function check(x, y, s, col, lw = 4) { ctx.save(); ctx.strokeStyle = col; ctx.lineWidth = lw; ctx.lineCap = ctx.lineJoin = 'round';
  ctx.beginPath(); ctx.moveTo(x - s * .5, y); ctx.lineTo(x - s * .12, y + s * .38); ctx.lineTo(x + s * .55, y - s * .4); ctx.stroke(); ctx.restore(); }
function cross(x, y, s, col, lw = 4) { ctx.save(); ctx.strokeStyle = col; ctx.lineWidth = lw; ctx.lineCap = 'round'; ctx.beginPath();
  ctx.moveTo(x - s / 2, y - s / 2); ctx.lineTo(x + s / 2, y + s / 2); ctx.moveTo(x + s / 2, y - s / 2); ctx.lineTo(x - s / 2, y + s / 2); ctx.stroke(); ctx.restore(); }

/* ---------------------------------------------------------------- state from the real run */
const S = { view: null, scenarios: [], runId: null, frame: null, chosen: null, stage: -1, since: 0, lastRunning: 0 };

function derive() {
  const v = S.view;
  if (!v) return { idx: -1, idle: true };
  const ev = v.events || [], last = ev[ev.length - 1] || {};
  if (v.state === 'error') return { idx: S.lastRunning, error: last.label || 'تعذّر التشغيل' };
  if (v.state === 'done') {
    const bad = v.result.review.some(r => r.status !== 'pass');
    const auto = bad ? 5 : 7;
    return { idx: S.chosen !== null ? S.chosen : auto, done: true };
  }
  let idx = 0;
  if (last.actor === 'reviewer' && last.label.startsWith('مطابقة')) idx = 5;
  else if ((v.live && v.live.actor === 'reviewer') || last.actor === 'reviewer') idx = 4;
  else if (v.live && v.live.actor === 'examiner') idx = v.live.action === 'fill' ? 2 : 3;
  else if (ev.some(e => e.actor === 'examiner')) idx = 1;
  S.lastRunning = idx;
  return { idx, running: true };
}

function metrics(d) {
  const v = S.view, total = S.scenarios.length, ev = (v && v.events) || [];
  const observed = ev.filter(e => e.actor === 'examiner' && e.evidence).map(e => e.case);
  const fields = S.scenarios.filter(c => observed.includes(c.id)).reduce((n, c) => n + c.fields.length, 0);
  if (v && v.state === 'done') {
    const r = v.result, fails = r.review.filter(x => x.status === 'fail').length;
    return [['السيناريوهات', 'SCENARIOS', `${total}/${total}`, C.tealL], ['الإجراءات', 'ACTIONS', r.ledger.length, C.tealL],
      ['الحقول المرصودة', 'FIELDS', r.review.reduce((n, x) => n + x.fields.length, 0), C.tealL],
      ['العيوب', 'DEFECTS', fails, fails ? C.orange : C.tealL],
      ['الأدلة الموثّقة', 'EVIDENCE', `${r.review.filter(x => x.evidence_valid).length}/${total}`, C.tealL]];
  }
  return [['السيناريوهات', 'SCENARIOS', `${observed.length}/${total || '—'}`, C.tealL],
    ['الإجراءات', 'ACTIONS', v && v.live ? v.live.seq : 0, C.tealL], ['الحقول المرصودة', 'FIELDS', fields, C.tealL],
    ['العيوب', 'DEFECTS', '—', C.dim], ['الأدلة', 'EVIDENCE', observed.length, C.tealL]];
}

/* ---------------------------------------------------------------- room + HUD */
function drawRoom(t) {
  const g = ctx.createLinearGradient(0, 0, 0, H); g.addColorStop(0, C.bg1); g.addColorStop(.66, C.bg0); g.addColorStop(1, '#030914');
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H); glowDot(W / 2, 420, 900, 'rgba(20,195,176,0.10)');
  ctx.save(); ctx.strokeStyle = 'rgba(94,234,212,0.06)'; ctx.lineWidth = 1;
  for (let x = 0; x <= W; x += 96) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, 700); ctx.stroke(); }
  for (let y = 40; y <= 700; y += 96) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); } ctx.restore();
  ctx.fillStyle = 'rgba(20,195,176,0.25)'; ctx.fillRect(0, 700, W, 2);
  ctx.save(); ctx.beginPath(); ctx.rect(0, 702, W, H - 702); ctx.clip(); ctx.strokeStyle = 'rgba(20,195,176,0.13)'; ctx.lineWidth = 1.2;
  for (let i = -16; i <= 16; i++) { ctx.beginPath(); ctx.moveTo(W / 2 + i * 60, 702); ctx.lineTo(W / 2 + i * 260, H); ctx.stroke(); }
  const off = (t * 0.35) % 1;
  for (let i = 0; i < 8; i++) { const k = (i + off) / 8, y = 702 + Math.pow(k, 2.1) * (H - 702); ctx.globalAlpha = .25 + k * .6;
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); } ctx.restore();
  for (const side of [0, 1]) { const x0 = side ? W - 70 : 18;
    for (let r = 0; r < 11; r++) { const y = 150 + r * 44; ctx.fillStyle = 'rgba(16,42,76,0.75)'; rr(x0, y, 52, 34, 5); ctx.fill();
      for (let j = 0; j < 4; j++) { const on = hash(r * 7 + j * 3 + side * 50 + Math.floor(t * 3 + j)) > .45;
        ctx.fillStyle = on ? (j === 3 && (r + side) % 4 === 0 ? C.orange : C.teal) : 'rgba(94,234,212,.12)'; ctx.fillRect(x0 + 8 + j * 10, y + 14, 6, 6); } } }
  for (let i = 0; i < 40; i++) { const px = hash(i) * W, sp = 8 + hash(i + 9) * 18, py = (hash(i + 3) * 760 - t * sp + 2000) % 760;
    glowDot(px, py, 2 + hash(i + 5) * 3, i % 5 === 0 ? 'rgba(255,122,26,.7)' : 'rgba(94,234,212,.6)', .5); }
}

function elapsed() {
  const v = S.view; if (!v || !v.events || !v.events.length) return 0;
  const start = Date.parse(v.events[0].at);
  const end = v.state === 'running' ? Date.now() : Date.parse(v.events[v.events.length - 1].at);
  return Math.max(0, (end - start) / 1000);
}

function drawHUD(t, d) {
  ctx.fillStyle = C.teal; rr(W - 56, 40, 10, 44, 3); ctx.fill();
  ar('رقيب · غرفة عمليات التدقيق', W - 72, 54, { size: 26, w: 600 });
  txt('RAQEEB · DUAL-AGENT AUDIT ROOM', W - 72, 84, { size: 13, w: 600, color: C.mute, ls: 2, align: 'right' });
  const e = elapsed(), tc = `T+${String(Math.floor(e / 60)).padStart(2, '0')}:${String(Math.floor(e % 60)).padStart(2, '0')}.${Math.floor((e % 1) * 10)}`;
  txt(tc, 46, 52, { size: 22, w: 700, font: F.mono });
  const running = S.view && S.view.state === 'running';
  ctx.fillStyle = running ? (Math.sin(t * 6) > 0 || reduce ? C.red : 'rgba(255,90,78,.35)') : d.error ? C.red : C.dim; ctx.beginPath(); ctx.arc(52, 82, 5, 0, 7); ctx.fill();
  txt(running ? 'LIVE · 2 AGENTS' : d.error ? 'RUN STOPPED' : S.view ? 'RUN COMPLETE' : 'STANDBY', 66, 82, { size: 13, w: 600, color: C.mute, ls: 1.5 });
  if (d.idx >= 0) {
    const st = STAGES[d.idx], hot = d.error || (st.k === 'detect' && hasDefect());
    const acc = hot ? C.orange : C.tealL;
    txt(`${String(d.idx + 1).padStart(2, '0')}  ·  ${d.error ? 'RUN STOPPED' : st.en}`, W / 2, 60, { size: 26, w: 800, align: 'center', ls: 3, color: acc, glow: acc, glowB: 18 });
    ar(d.error ? 'توقّف التشغيل' : st.ar, W / 2, 104, { size: 26, align: 'center' });
  } else {
    txt('SYSTEM READY', W / 2, 60, { size: 26, w: 800, align: 'center', ls: 3, color: C.tealL, glow: C.tealL, glowB: 18 });
    ar('جاهز للتشغيل', W / 2, 104, { size: 26, align: 'center' });
  }
}
const hasDefect = () => S.view && S.view.state === 'done' && S.view.result.review.some(r => r.status === 'fail');

/* ---------------------------------------------------------------- robots (from the owner's drawRobot) */
function arm(sx, sy, a1, a2, dir, col, l1 = 74, l2 = 70) {
  const ex = sx + Math.sin(a1) * l1 * dir, ey = sy + Math.cos(a1) * l1, hx = ex + Math.sin(a1 + a2) * l2 * dir, hy = ey + Math.cos(a1 + a2) * l2;
  ctx.save(); ctx.lineCap = 'round'; ctx.strokeStyle = '#2B4F82'; ctx.lineWidth = 22; ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(ex, ey); ctx.lineTo(hx, hy); ctx.stroke();
  ctx.strokeStyle = '#D9E3EF'; ctx.lineWidth = 14; ctx.stroke(); ctx.fillStyle = col; ctx.beginPath(); ctx.arc(ex, ey, 9, 0, 7); ctx.fill();
  ctx.fillStyle = '#E8EEF6'; ctx.beginPath(); ctx.arc(hx, hy, 15, 0, 7); ctx.fill(); ctx.strokeStyle = col; ctx.lineWidth = 3; ctx.stroke(); ctx.restore();
  return { x: hx, y: hy };
}
function pose(A, d, t) {
  const s = { lookX: .85, lookY: -.1, inA: [.25, .15], outA: [.12, .1], beam: 0, typing: 0, scan: 0, eye: 'normal', blink: A.id === '01' ? 0 : 1.7 };
  const ex = A.id === '01', k = d.idle ? 'idle' : d.error ? 'error' : STAGES[d.idx].k, fail = hasDefect();
  const wob = reduce ? 0 : 1;
  switch (k) {
    case 'idle': s.lookX = .3; break;
    case 'plan': s.lookY = -.8; s.lookX = Math.sin(t * 2.2 + (ex ? 0 : 1)) * .5 * wob; s.inA = [.9, 1.9]; break;
    case 'browse': if (ex) { s.inA = [2.05, .15]; s.beam = 1; s.lookY = -.2; } break;
    case 'entry': if (ex) { s.typing = 1; s.lookY = .35; const b = Math.sin(t * 22) * .12 * wob, c = Math.cos(t * 19) * .12 * wob;
      s.inA = [1.25 + b, .55 - b]; s.outA = [.85 + c, .9 + c]; } break;
    case 'test': if (ex) { s.inA = [1.2, .6]; s.typing = .5; } break;
    case 'recheck': if (!ex) { s.inA = [1.75, .35]; s.scan = 1; s.typing = .5; } else { s.inA = [.9, 1.9]; s.lookY = -.3; } break;
    case 'detect': if (fail) { if (!ex) { s.eye = 'alert'; s.inA = [2.0, .2]; s.scan = 1; } else s.eye = 'wide'; } else { s.eye = 'happy'; } break;
    case 'evidence': if (!ex) { s.inA = [1.6, .6]; s.scan = 1; } else s.inA = [.9, 1.9]; break;
    case 'report': if (fail) { if (!ex) { s.eye = 'alert'; s.inA = [1.6, .5]; } } else { s.eye = 'happy'; s.inA = [2.6, .3]; s.outA = [.4, .2]; } break;
    case 'error': s.eye = 'wide'; s.lookY = -.2; break;
  }
  return s;
}
function drawRobot(A, d, t) {
  const s = pose(A, d, t), dd = A.dir, bob = reduce ? 0 : Math.sin(t * 2.1 + (dd > 0 ? 0 : 1.3)) * 7, x = A.x, y = A.y + bob;
  ctx.save(); const sg = ctx.createRadialGradient(x, 800, 4, x, 800, 120);
  sg.addColorStop(0, A.col === C.teal ? 'rgba(20,195,176,.55)' : 'rgba(255,122,26,.55)'); sg.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = sg; ctx.beginPath(); ctx.ellipse(x, 800, 130 - bob, 22, 0, 0, 7); ctx.fill(); ctx.restore();
  const tg = ctx.createLinearGradient(0, y + 250, 0, 790); tg.addColorStop(0, A.col); tg.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.save(); ctx.globalAlpha = .45; ctx.fillStyle = tg; ctx.beginPath(); ctx.moveTo(x - 26, y + 262); ctx.lineTo(x + 26, y + 262);
  ctx.lineTo(x + 8, 790); ctx.lineTo(x - 8, 790); ctx.fill(); ctx.restore();
  const shY = y + 118; arm(x - 98 * dd, shY, -s.outA[0], -s.outA[1], dd, A.col);
  const tgr = ctx.createLinearGradient(x - 90, y + 100, x + 90, y + 280); tgr.addColorStop(0, '#1D467E'); tgr.addColorStop(1, '#0E2747');
  ctx.fillStyle = tgr; ctx.beginPath(); ctx.moveTo(x - 92, y + 104); ctx.lineTo(x + 92, y + 104); ctx.quadraticCurveTo(x + 98, y + 104, x + 92, y + 130);
  ctx.lineTo(x + 58, y + 262); ctx.quadraticCurveTo(x + 54, y + 272, x + 42, y + 272); ctx.lineTo(x - 42, y + 272);
  ctx.quadraticCurveTo(x - 54, y + 272, x - 58, y + 262); ctx.lineTo(x - 92, y + 130); ctx.quadraticCurveTo(x - 98, y + 104, x - 92, y + 104); ctx.closePath(); ctx.fill();
  ctx.strokeStyle = A.col; ctx.lineWidth = 2.5; ctx.stroke();
  glowDot(x, y + 172, 46, A.col === C.teal ? 'rgba(20,195,176,.5)' : 'rgba(255,122,26,.5)', reduce ? .8 : .6 + .4 * Math.sin(t * 4));
  ctx.fillStyle = C.navy; rr(x - 40, y + 140, 80, 62, 12); ctx.fill(); ctx.strokeStyle = A.colL; ctx.lineWidth = 2; ctx.stroke();
  txt(A.id, x, y + 172, { size: 34, w: 700, align: 'center', color: A.colL, font: F.mono, glow: A.col });
  for (let i = 0; i < 3; i++) { ctx.fillStyle = (Math.floor(t * 4) % 3 === i) ? A.colL : 'rgba(244,248,252,.25)'; ctx.fillRect(x - 22 + i * 18, y + 222, 10, 5); }
  ctx.fillStyle = '#2B4F82'; rr(x - 22, y + 74, 44, 34, 8); ctx.fill();
  const hx = x + s.lookX * 6 * dd;
  ctx.save(); ctx.translate(hx, y); ctx.rotate(s.lookX * .04 * dd + (s.eye === 'happy' && !reduce ? Math.sin(t * 5) * .04 : 0));
  for (const sd of [-1, 1]) { ctx.fillStyle = '#2B4F82'; rr(sd * 112 - 12, -26, 24, 52, 8); ctx.fill(); ctx.fillStyle = A.col; ctx.fillRect(sd * 112 - 3, -14, 6, 28); }
  ctx.strokeStyle = '#D9E3EF'; ctx.lineWidth = 5; ctx.beginPath(); ctx.moveTo(0, -78); ctx.lineTo(0, -112); ctx.stroke();
  const ab = reduce || Math.sin(t * 5 + (dd > 0 ? 0 : 1)) > 0 || s.eye === 'alert';
  glowDot(0, -118, 26, A.col === C.teal ? 'rgba(94,234,212,.8)' : 'rgba(255,176,103,.85)', ab ? 1 : .35);
  ctx.fillStyle = ab ? A.colL : A.col; ctx.beginPath(); ctx.arc(0, -118, 8, 0, 7); ctx.fill();
  const hg = ctx.createLinearGradient(0, -80, 0, 80); hg.addColorStop(0, '#FFFFFF'); hg.addColorStop(1, '#C9D6E6');
  ctx.fillStyle = hg; rr(-104, -80, 208, 156, 46); ctx.fill(); ctx.strokeStyle = 'rgba(11,31,58,.25)'; ctx.lineWidth = 2; ctx.stroke();
  ctx.fillStyle = C.navy; rr(-84, -54, 168, 100, 32); ctx.fill();
  const ecol = s.eye === 'alert' ? C.orange : A.colL, ex = s.lookX * 16 * dd, ey = s.lookY * 12;
  const bt = (t + s.blink) % 3.3, blink = !reduce && bt < .12 ? 1 - Math.abs(bt - .06) / .06 : 0;
  ctx.save(); ctx.shadowColor = ecol; ctx.shadowBlur = 18; ctx.fillStyle = ecol; ctx.strokeStyle = ecol;
  for (const sd of [-1, 1]) { const cx = sd * 36 + ex, cy = -6 + ey;
    if (s.eye === 'happy') { ctx.lineWidth = 7; ctx.lineCap = 'round'; ctx.beginPath(); ctx.arc(cx, cy + 8, 15, Math.PI * 1.1, Math.PI * 1.9); ctx.stroke(); }
    else { const eh = (s.eye === 'wide' ? 38 : s.eye === 'alert' ? 20 : 32) * (1 - blink * .9), ew = s.eye === 'alert' ? 34 : 24;
      if (s.eye === 'alert') { ctx.save(); ctx.translate(cx, cy); ctx.rotate(sd * -.25); rr(-ew / 2, -eh / 2, ew, eh, 7); ctx.fill(); ctx.restore(); }
      else { rr(cx - ew / 2, cy - eh / 2, ew, eh, 10); ctx.fill(); } } }
  ctx.restore();
  ctx.fillStyle = s.eye === 'alert' ? 'rgba(255,122,26,.6)' : 'rgba(94,234,212,.35)'; rr(-18 + ex * .5, 30, 36, 4, 2); ctx.fill();
  ctx.restore();
  const hand = arm(x + 98 * dd, shY, s.inA[0], s.inA[1], dd, A.col);
  if (s.beam) beam(hand.x, hand.y, SCR.x + (dd < 0 ? SCR.w - 60 : 60), SCR.y + SCR.h * .45, t);
  if (s.scan) { const tx = dd > 0 ? SCR.x + 40 : SCR.x + SCR.w - 40;
    ctx.save(); ctx.globalAlpha = .45; const g = ctx.createLinearGradient(hx + ex, y - 6, tx, SCR.y + SCR.h / 2);
    g.addColorStop(0, s.eye === 'alert' ? 'rgba(255,122,26,.7)' : (A.col === C.teal ? 'rgba(20,195,176,.6)' : 'rgba(255,122,26,.6)')); g.addColorStop(1, 'rgba(255,122,26,.03)');
    ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(hx + ex, y - 6); const sy = SCR.y + SCR.h / 2 + (reduce ? 0 : Math.sin(t * 2) * 90);
    ctx.lineTo(tx, sy - 90); ctx.lineTo(tx, sy + 90); ctx.closePath(); ctx.fill(); ctx.restore(); }
  if (s.typing > 0) holoKeys(x + 150 * dd, y + 268, dd, s.typing, t, A);
}
function beam(x0, y0, x1, y1, t) { ctx.save(); const g = ctx.createLinearGradient(x0, y0, x1, y1); g.addColorStop(0, 'rgba(94,234,212,.9)'); g.addColorStop(1, 'rgba(94,234,212,.15)');
  ctx.strokeStyle = g; ctx.lineWidth = 4; ctx.setLineDash([14, 10]); ctx.lineDashOffset = reduce ? 0 : -t * 120;
  ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke(); ctx.setLineDash([]); glowDot(x0, y0, 30, 'rgba(94,234,212,.8)'); ctx.restore(); }
function holoKeys(cx, cy, d, a, t, A) { ctx.save(); ctx.globalAlpha *= a; ctx.translate(cx, cy); ctx.transform(1, 0, -.35 * d, 1, 0, 0);
  const teal = A.col === C.teal; ctx.fillStyle = teal ? 'rgba(20,195,176,.12)' : 'rgba(255,122,26,.12)'; ctx.strokeStyle = teal ? 'rgba(94,234,212,.7)' : 'rgba(255,176,103,.7)'; ctx.lineWidth = 2;
  rr(-110, -26, 220, 56, 8); ctx.fill(); ctx.stroke();
  for (let r = 0; r < 3; r++) for (let c = 0; c < 10; c++) { const lit = !reduce && hash(r * 31 + c * 7 + Math.floor(t * 14)) > .82;
    ctx.fillStyle = lit ? A.colL : (teal ? 'rgba(94,234,212,.25)' : 'rgba(255,176,103,.25)'); ctx.fillRect(-100 + c * 20.5, -18 + r * 16, 15, 11); }
  ctx.restore(); }

function plate(A, status, hot) {
  const x = A.x, y = 876; ctx.fillStyle = 'rgba(11,31,58,.92)'; rr(x - 170, y - 56, 340, 112, 14); ctx.fill();
  ctx.strokeStyle = A.col; ctx.lineWidth = 2; ctx.stroke(); ctx.fillStyle = A.col; rr(x + 162, y - 56, 8, 112, 4); ctx.fill();
  ar(A.ar, x + 146, y - 28, { size: 24, w: 600 });
  txt(`AGENT ${A.id} · ${A.name.toUpperCase()}`, x + 146, y + 2, { size: 12, w: 700, color: A.colL, ls: 1.5, align: 'right' });
  ctx.fillStyle = hot ? C.orange : C.teal; ctx.beginPath(); ctx.arc(x + 140, y + 32, 4, 0, 7); ctx.fill();
  ar(status, x + 128, y + 32, { size: 15, color: C.mute, max: 290 });
}
function statuses(d) {
  if (d.idle) return ['في الانتظار', 'في الانتظار'];
  if (d.error) return ['توقّف', 'توقّف'];
  const live = S.view.live, label = live && live.case ? (S.scenarios.find(c => c.id === live.case) || {}).label : '';
  const fail = hasDefect();
  return {
    plan: ['يقرأ خطة السيناريوهات', 'يحمّل قواعد المرجع'], browse: ['يفتح المنصة', 'يراقب'],
    entry: [(ACTION_AR[live && live.action] || 'يعمل') + (label ? ' · ' + label : ''), 'يراقب'],
    test: [(ACTION_AR[live && live.action] || 'يختبر') + (label ? ' · ' + label : ''), 'يراقب'],
    recheck: ['أنهى دوره', 'يعيد التنفيذ مستقلًا' + (label ? ' · ' + label : '')],
    detect: [fail ? 'لاحظ قيمة مخالفة' : 'لا عيوب', fail ? 'رصد عيبًا مؤكَّدًا' : 'طابقت كل الحالات'],
    evidence: ['قدّم الصور والبصمات', 'تحقق من البصمات والتوقيع'],
    report: ['اكتملت المهمة', 'وقّع التقرير'] }[STAGES[d.idx].k];
}

/* ---------------------------------------------------------------- wall screen */
function frameBox() {
  ctx.save(); glowDot(SCR.x + SCR.w / 2, SCR.y + SCR.h / 2, 620, 'rgba(20,195,176,.10)');
  ctx.fillStyle = '#0A1A33'; rr(SCR.x - 14, SCR.y - 14, SCR.w + 28, SCR.h + 28, 22); ctx.fill();
  ctx.strokeStyle = 'rgba(94,234,212,.45)'; ctx.lineWidth = 2; ctx.stroke(); ctx.strokeStyle = C.tealL; ctx.lineWidth = 4; ctx.lineCap = 'round';
  for (const [cx, cy, sx, sy] of [[SCR.x - 14, SCR.y - 14, 1, 1], [SCR.x + SCR.w + 14, SCR.y - 14, -1, 1], [SCR.x - 14, SCR.y + SCR.h + 14, 1, -1], [SCR.x + SCR.w + 14, SCR.y + SCR.h + 14, -1, -1]]) {
    ctx.beginPath(); ctx.moveTo(cx, cy + 34 * sy); ctx.lineTo(cx, cy); ctx.lineTo(cx + 34 * sx, cy); ctx.stroke(); }
  ctx.fillStyle = '#081428'; rr(SCR.x, SCR.y, SCR.w, SCR.h, 12); ctx.fill(); ctx.fillStyle = '#0E2442'; ctx.fillRect(SCR.x + SCR.w / 2 - 40, SCR.y + SCR.h + 14, 80, 22); ctx.restore();
}
const R = SCR.x + SCR.w - 32, L = SCR.x + 32;
function head(arT, enT, right) { ar(arT, R, SCR.y + 36, { size: 20, color: C.tealL }); if (right) ar(right, L, SCR.y + 36, { size: 15, w: 600, color: C.mute, align: 'left' });
  txt(enT, R, SCR.y + 62, { size: 11, w: 700, color: C.dim, ls: 2, align: 'right' }); }

function screenIdle() {
  head('السيناريوهات الجاهزة', 'SCENARIO PLAN', `${S.scenarios.length} حالات`);
  S.scenarios.forEach((c, i) => { const y = SCR.y + 96 + i * 62; ctx.fillStyle = 'rgba(16,42,76,.85)'; rr(SCR.x + 24, y, SCR.w - 48, 50, 10); ctx.fill();
    txt(`TC-0${i + 1}`, R - 6, y + 25, { size: 14, w: 700, font: F.mono, color: C.mute, align: 'right' });
    ar(c.label, R - 82, y + 25, { size: 19, max: 560 });
    ctx.fillStyle = C.dim; ctx.beginPath(); ctx.arc(L + 18, y + 25, 5, 0, 7); ctx.fill(); });
}
function screenLive(d) {
  const live = S.view.live || {}, want = STAGES[d.idx].k === 'recheck' ? 'reviewer' : live.actor;
  const img = live.actor === want ? S.frame : null;  // never show the examiner's last picture as the reviewer's
  if (img && img.complete && img.naturalWidth) {
    const k = Math.min(SCR.w / img.naturalWidth, SCR.h / img.naturalHeight), w = img.naturalWidth * k, h = img.naturalHeight * k;
    ctx.drawImage(img, SCR.x + (SCR.w - w) / 2, SCR.y + (SCR.h - h) / 2, w, h);
  } else {
    ar(want === 'reviewer' ? 'المدقق يفتح متصفحًا مستقلًا…' : 'يفتح المنصة الاصطناعية…', SCR.x + SCR.w / 2, SCR.y + SCR.h / 2 - 10, { size: 24, align: 'center', color: C.tealL });
    txt('127.0.0.1 · /fixture', SCR.x + SCR.w / 2, SCR.y + SCR.h / 2 + 30, { size: 15, font: F.mono, align: 'center', color: C.mute });
  }
  const who = want === 'reviewer' ? A2 : A1, label = (S.scenarios.find(c => c.id === live.case) || {}).label;
  ctx.fillStyle = 'rgba(4,13,30,.82)'; rr(SCR.x + 12, SCR.y + 12, SCR.w - 24, 44, 10); ctx.fill();
  ctx.fillStyle = who.col; rr(R - 4, SCR.y + 22, 6, 24, 3); ctx.fill();
  ar(`${who.ar}${img && label ? ' · ' + label : ''}`, R - 14, SCR.y + 34, { size: 17, max: 520 });
  txt(img ? `LIVE · ${(live.action || 'open').toUpperCase()} · #${live.seq || 0}` : 'LIVE · OPEN', L - 8, SCR.y + 34, { size: 12, w: 700, font: F.mono, color: who.colL });
}
function screenSuite(t) {
  const r = S.view.result, rows = r.review, fails = rows.filter(x => x.status === 'fail'), bad = rows.find(x => x.status !== 'pass');
  head('نتائج السيناريوهات', 'SCENARIO TEST SUITE', `نجح ${rows.filter(x => x.status === 'pass').length} · فشل ${fails.length}`);
  const listW = bad ? 400 : SCR.w - 48;
  rows.forEach((row, i) => { const y = SCR.y + 86 + i * 70, f = row.status !== 'pass', x0 = SCR.x + SCR.w - 24 - listW;
    ctx.fillStyle = f ? 'rgba(255,122,26,.16)' : 'rgba(16,42,76,.85)'; rr(x0, y, listW, 56, 10); ctx.fill();
    if (f) { ctx.strokeStyle = C.orange; ctx.lineWidth = 2.5; ctx.stroke(); }
    txt(`TC-0${i + 1}`, x0 + listW - 14, y + 28, { size: 13, w: 700, font: F.mono, color: C.mute, align: 'right' });
    ar((S.scenarios[i] || {}).label || row.id, x0 + listW - 80, y + 28, { size: 16, max: listW - 140 });
    const bx = x0 + 28;
    if (row.status === 'pass') { ctx.fillStyle = 'rgba(20,195,176,.2)'; ctx.beginPath(); ctx.arc(bx, y + 28, 15, 0, 7); ctx.fill(); check(bx, y + 29, 14, C.tealL, 3); }
    else if (row.status === 'fail') { ctx.fillStyle = C.orange; ctx.beginPath(); ctx.arc(bx, y + 28, 15, 0, 7); ctx.fill(); cross(bx, y + 28, 11, C.white, 3.5); }
    else { ctx.fillStyle = C.orangeL; ctx.beginPath(); ctx.arc(bx, y + 28, 15, 0, 7); ctx.fill(); txt('!', bx, y + 29, { size: 18, w: 800, align: 'center', color: C.bg0 }); } });
  if (!bad) return;
  const px = SCR.x + 24, py = SCR.y + 86, pw = SCR.w - 48 - listW - 20, ph = 346, field = bad.fields.find(f => f.examiner !== f.expected && String(f.examiner) !== String(f.expected)) || bad.fields[0];
  ctx.fillStyle = '#1A1726'; rr(px, py, pw, ph, 14); ctx.fill(); ctx.strokeStyle = C.orange; ctx.lineWidth = 2.5; ctx.stroke();
  ctx.fillStyle = C.orange; rr(px, py, pw, 46, 14); ctx.fill(); ctx.fillRect(px, py + 26, pw, 20);
  ar(bad.status === 'fail' ? 'عيب مؤكَّد' : 'يحتاج مراجعة', px + pw - 20, py + 23, { size: 18 });
  txt(`DEFECT · ${bad.id.toUpperCase()}`, px + 18, py + 23, { size: 13, w: 800, ls: 1 });
  const fmt = v => v == null ? 'غير متاح' : Array.isArray(v) ? v.join('، ') : (v === '' ? '(فارغ)' : String(v));
  const rows2 = [['الحقل', FIELD_AR[field.field] || field.field, C.white], ['المتوقَّع (المرجع)', fmt(field.expected), C.tealL],
    ['ما رآه الفاحص', fmt(field.examiner), C.orangeL], ['ما رآه المراجع', fmt(field.reviewer), C.orangeL]];
  rows2.forEach(([k, v, col], i) => { const yy = py + 78 + i * 58; ar(k, px + pw - 20, yy, { size: 13, color: C.mute }); ar(v, px + pw - 20, yy + 24, { size: 19, color: col, max: pw - 40 }); });
  const agree = bad.status === 'fail';
  ar(agree ? 'تكرّر عند الطرفين' : 'اختلف الطرفان', px + pw - 20, py + ph - 26, { size: 15 });
  for (let i = 0; i < 2; i++) { ctx.fillStyle = agree || i === 0 ? C.orange : 'rgba(255,122,26,.2)'; rr(px + 20 + i * 30, py + ph - 36, 22, 20, 5); ctx.fill(); }
  txt(agree ? '2/2' : '1/2', px + 86, py + ph - 26, { size: 14, w: 700, font: F.mono, color: C.orangeL });
}
function screenEvidence() {
  const r = S.view.result; head('سلسلة الأدلة', 'EVIDENCE CHAIN', `سليمة ${r.review.filter(x => x.evidence_valid).length} من ${r.review.length}`);
  r.cases.forEach((c, i) => { const y = SCR.y + 86 + i * 62, ok = r.review[i].evidence_valid;
    ctx.fillStyle = 'rgba(16,42,76,.85)'; rr(SCR.x + 24, y, SCR.w - 48, 50, 10); ctx.fill();
    txt(`E-0${i + 1}`, R - 6, y + 25, { size: 14, w: 700, font: F.mono, color: C.mute, align: 'right' });
    ar((S.scenarios[i] || {}).label || c.id, R - 72, y + 25, { size: 16, max: 330 });
    txt(`${c.evidence} · sha256 ${c.sha256.slice(0, 12)}…`, L + 44, y + 25, { size: 13, font: F.mono, color: C.mute });
    if (ok) check(L + 14, y + 26, 14, C.tealL, 3); else cross(L + 14, y + 25, 11, C.orange, 3.5); });
  const y = SCR.y + 86 + r.cases.length * 62 + 6; ctx.fillStyle = 'rgba(20,195,176,.12)'; rr(SCR.x + 24, y, SCR.w - 48, 44, 10); ctx.fill();
  ar('التقرير موقّع · HMAC-SHA256', R - 6, y + 22, { size: 16, color: C.tealL }); check(L + 14, y + 23, 14, C.tealL, 3);
}
function screenReport() {
  const r = S.view.result, code = r.status, col = code === 'pass' ? C.tealL : C.orange;
  head('التقرير النهائي', 'FINAL REPORT', `الإصدار ${r.version}`);
  const cx = SCR.x + SCR.w / 2; ctx.save(); ctx.strokeStyle = col; ctx.lineWidth = 4; rr(cx - 230, SCR.y + 104, 460, 112, 18); ctx.stroke(); ctx.restore();
  ar(r.status_label, cx, SCR.y + 146, { size: 40, align: 'center', color: col, glow: col, glowB: 14 });
  txt(code === 'pass' ? 'PASSED' : code === 'fail' ? 'DOES NOT MEET EXPECTATIONS' : 'NEEDS REVIEW', cx, SCR.y + 192, { size: 14, w: 800, align: 'center', ls: 3, color: C.mute });
  const dur = (Date.parse(r.finished_at) - Date.parse(r.started_at)) / 1000;
  const stats = [['نجح', r.review.filter(x => x.status === 'pass').length], ['فشل', r.review.filter(x => x.status === 'fail').length],
    ['يحتاج مراجعة', r.review.filter(x => x.status === 'review').length], ['المدة (ث)', dur.toFixed(1)]];
  stats.forEach(([k, v], i) => { const x = SCR.x + SCR.w - 32 - i * 186 - 170; ctx.fillStyle = 'rgba(16,42,76,.85)'; rr(x, SCR.y + 248, 170, 96, 12); ctx.fill();
    ar(k, x + 156, SCR.y + 274, { size: 15, color: C.mute }); txt(String(v), x + 156, SCR.y + 316, { size: 30, w: 700, font: F.mono, align: 'right' }); });
  ar(`الفاحص: ${r.examiner}`, R, SCR.y + 378, { size: 14, color: C.mute, max: SCR.w - 64 });
  ar('موقّع HMAC-SHA256 · الأدلة والسجل داخل التقرير', R, SCR.y + 412, { size: 14, color: C.tealL });
  ar('نزّل التقرير من أسفل الشاشة', R, SCR.y + 446, { size: 14, color: C.mute });
}
function screenError(d) {
  ctx.fillStyle = 'rgba(255,90,78,.12)'; rr(SCR.x + 24, SCR.y + 24, SCR.w - 48, SCR.h - 48, 14); ctx.fill();
  ar('توقّف التشغيل', SCR.x + SCR.w / 2, SCR.y + 170, { size: 34, align: 'center', color: C.red });
  ar(d.error, SCR.x + SCR.w / 2, SCR.y + 240, { size: 19, align: 'center', max: SCR.w - 100 });
  ar('راجع «⚙ الإعدادات» ثم أعد التشغيل', SCR.x + SCR.w / 2, SCR.y + 300, { size: 16, align: 'center', color: C.mute });
}
function scanlines(t) { ctx.save(); ctx.globalAlpha = .05; ctx.fillStyle = '#000'; for (let y = SCR.y; y < SCR.y + SCR.h; y += 4) ctx.fillRect(SCR.x, y, SCR.w, 2);
  if (!reduce) { ctx.globalAlpha = .06; const sy = SCR.y + ((t * 160) % SCR.h), g = ctx.createLinearGradient(0, sy - 40, 0, sy);
    g.addColorStop(0, 'rgba(94,234,212,0)'); g.addColorStop(1, 'rgba(94,234,212,1)'); ctx.fillStyle = g; ctx.fillRect(SCR.x, sy - 40, SCR.w, 40); } ctx.restore(); }

function drawMetrics(d) {
  metrics(d).forEach(([a, e, v, col], i) => { const tw = 152, gap = 10, tx = SCR.x + SCR.w - (i + 1) * tw - i * gap, y = 690;
    ctx.fillStyle = 'rgba(11,31,58,.9)'; rr(tx, y, tw, 84, 12); ctx.fill(); const hot = e === 'DEFECTS' && col === C.orange;
    ctx.strokeStyle = hot ? C.orange : 'rgba(94,234,212,.22)'; ctx.lineWidth = hot ? 2.5 : 1.5; ctx.stroke();
    ar(a, tx + tw - 14, y + 20, { size: 14, color: C.mute, max: tw - 24 }); txt(e, tx + 14, y + 64, { size: 9, w: 700, color: C.dim, ls: 1 });
    txt(String(v), tx + tw - 14, y + 56, { size: 30, w: 700, font: F.mono, color: col, align: 'right' }); });
}

/* ---------------------------------------------------------------- frame */
function render(now) {
  const t = reduce ? 0 : now / 1000, d = derive();
  drawRoom(t); frameBox();
  ctx.save(); rr(SCR.x, SCR.y, SCR.w, SCR.h, 12); ctx.clip();
  if (d.idle) screenIdle();
  else if (d.error) screenError(d);
  else { const k = STAGES[d.idx].k;
    if (k === 'plan') screenIdle(); else if (['browse', 'entry', 'test', 'recheck'].includes(k)) screenLive(d);
    else if (k === 'detect') { if (S.view.state === 'done') screenSuite(t); else screenLive(d); }
    else if (k === 'evidence') screenEvidence(); else if (k === 'report') screenReport(); }
  scanlines(t); ctx.restore();
  drawMetrics(d);
  const st = statuses(d), fail = hasDefect();
  plate(A1, st[0], false); plate(A2, st[1], fail && !d.idle);
  drawRobot(A2, d, t); drawRobot(A1, d, t); drawHUD(t, d);
  const v = ctx.createRadialGradient(W / 2, H / 2, H * .5, W / 2, H / 2, H * 1.1); v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, 'rgba(0,0,0,.4)');
  ctx.fillStyle = v; ctx.fillRect(0, 0, W, H);
  const key = d.idx + '|' + !!d.done + '|' + !!d.error; if (S.onStage && key !== S.stage) { S.stage = key; S.onStage(d, hasDefect()); }
  describe(d, st);
}
let lastDesc = '';
function describe(d, st) { // a text equivalent of the canvas for screen readers
  const stage = d.idle ? 'جاهز للتشغيل' : d.error ? 'توقّف التشغيل: ' + d.error : STAGES[d.idx].ar;
  const text = `غرفة العمليات: ${stage}. المفتش: ${st[0]}. المدقق: ${st[1]}.`;
  if (text !== lastDesc) { lastDesc = text; canvas.setAttribute('aria-label', text);
    const a = document.getElementById('ex-s'), b = document.getElementById('rv-s'); if (a) a.textContent = st[0]; if (b) b.textContent = st[1]; }
}

let last = 0;
function loop(now) { if (!document.hidden && now - last > 33) { last = now; render(now); } requestAnimationFrame(loop); }

window.Room = {
  STAGES,
  init(el, onStage) {
    canvas = el; ctx = el.getContext('2d'); S.onStage = onStage;
    const mq = matchMedia('(prefers-reduced-motion: reduce)'); reduce = mq.matches; mq.addEventListener('change', e => { reduce = e.matches; });
    fetch('/api/scenarios').then(r => r.json()).then(j => { S.scenarios = j.cases; }).catch(() => {});
    document.fonts.ready.then(() => requestAnimationFrame(loop));
  },
  update(view, runId) { if (runId !== S.runId) { S.runId = runId; S.chosen = null; S.lastRunning = 0; } S.view = view; },
  frame(img) { S.frame = img; },
  choose(idx) { S.chosen = idx; },
  reset() { S.view = null; S.runId = null; S.chosen = null; S.frame = null; },
};
})();
