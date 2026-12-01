'use strict';
// One run's report (0.12): built from the verified, re-judged report (GET /api/run/<id>/detail). Printable.
const $=s=>document.querySelector(s);
function el(tag,text,cls){const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;}
const NUM=new Intl.NumberFormat('ar-SA-u-nu-latn');
const CH={ui:'من الواجهة','odoo-rpc':'من البيانات المخزّنة (RPC)'};
function when(iso){if(!iso)return '—';const d=new Date(iso);return d.toLocaleString('ar-SA-u-nu-latn-ca-gregory',{dateStyle:'medium',timeStyle:'short'});}
function dur(s){return s==null?'—':s<60?NUM.format(Math.round(s))+' ثانية':NUM.format(Math.floor(s/60))+' دقيقة و'+NUM.format(Math.round(s%60))+' ثانية';}
function show(v){return v==null||v===''?'لم يُقرأ':typeof v==='boolean'?(v?'نعم':'لا'):String(v);}
function chip(code,label){return el('span',label,'chip '+code);}
function dl(pairs){const d=el('dl','', 'meta');for(const[k,v]of pairs){if(v==null||v==='')continue;d.append(el('dt',k),el('dd',v));}return d;}

async function load(){
 const id=new URLSearchParams(location.search).get('id')||'';
 if(!/^[0-9a-f]{32}$/.test(id)){$('#r-head').replaceChildren(el('p','رقم تشغيل غير صالح.','warn'));return;}
 const r=await fetch('/api/run/'+id+'/detail');
 if(!r.ok){$('#r-head').replaceChildren(el('p','لا يوجد تقرير بهذا الرقم، أو لا يُتحقق من توقيعه.','warn'));return;}
 const x=await r.json(),s=x.summary;
 document.title='رقيب | '+s.name;$('#r-title').textContent=s.name;
 $('#r-md').href='/api/run/'+id+'/audit.md';$('#r-json').href='/api/run/'+id+'/'+s.file;
 if(s.status!=='pass'&&s.status!=='fail'&&s.status!=='review')$('#r-md').hidden=true;
 const head=$('#r-head');head.replaceChildren();
 const v=el('p',null,'verdict-line');v.append(el('span','الحكم: '),chip(s.status,s.status_label));
 if(s.cases!=null)v.append(el('span',' · '+NUM.format(s.passed)+' نجح · '+NUM.format(s.failed)+' فشل · '+NUM.format(s.review)+' يحتاج مراجعة · '+NUM.format(s.defects)+' عيب مؤكَّد','muted'));
 head.append(v);
 if(s.message)head.append(el('p',s.message,'warn'));
 head.append(dl([['النوع',s.type_label],['الهدف',s.target||s.name],['بدأ',when(s.started_at)],['المدة',dur(s.seconds)],
  ['بيئة التشغيل',x.environment],['بصير (الفاحص)',x.examiner],['برهان (المراجع)',x.reviewer],
  ['الأدلة',s.evidence_ok==null?null:s.evidence_ok?'كل الصور تطابق بصماتها':'صورة أو أكثر لا تطابق بصمتها'],
  ['التوقيع',(s.signature||'—')+' · تحقّق التوقيع وأُعيد الحكم من الملاحظات'],['رقم التشغيل',id]]));

 const list=$('#r-case-list');list.replaceChildren();
 if(!x.review){$('#r-cases').hidden=true;}
 for(const c of x.review||[]){
  const box=el('article',null,'case '+c.status),h=el('div',null,'case-head');
  h.append(el('b',c.case_label),chip(c.status,c.status_label));if(!c.evidence_valid)h.append(el('span','الدليل لا يطابق بصمته','warn'));
  box.append(h);
  const t=el('table'),hr=el('tr');['الحقل','المتوقع','بصير','برهان','الحكم'].forEach(k=>hr.append(el('th',k)));
  const th=el('thead');th.append(hr);const tb=el('tbody');
  for(const f of c.fields){const tr=el('tr');const rv=el('td',show(f.reviewer));if(f.channel)rv.append(el('div',CH[f.channel]||f.channel,'muted'));
   const st=el('td');st.append(chip(f.status,{pass:'نجح',fail:'فشل',review:'مراجعة'}[f.status]));
   tr.append(el('td',f.name||f.field),el('td',show(f.expected)),el('td',show(f.examiner)),rv,st);tb.append(tr);}
  t.append(th,tb);const wrap=el('div',null,'scroll');wrap.append(t);box.append(wrap);
  const a=el('a',null,'evidence');a.href='/api/run/'+id+'/'+c.evidence;a.target='_blank';a.rel='noopener';
  const img=el('img');img.src=a.href;img.alt='دليل '+c.case_label;img.loading='lazy';a.append(img);box.append(a);
  list.append(box);
 }
 const led=x.ledger||[],deny=led.filter(e=>e.decision==='deny');
 const lb=$('#r-ledger-body');lb.replaceChildren(el('p','سمحت البوابة بـ '+NUM.format(led.length-deny.length)+' إجراء، ورفضت '+NUM.format(deny.length)+'.'));
 if(deny.length){const t=el('table'),hr=el('tr');['الدور','الحالة','الإجراء','السبب'].forEach(k=>hr.append(el('th',k)));t.append(hr);
  for(const e of deny){const tr=el('tr');tr.append(el('td',e.actor==='examiner'?'بصير':'برهان'),el('td',e.case||'—'),el('td',(e.step||{}).action||'—'),el('td',e.reason||'—'));t.append(tr);}lb.append(t);}
 $('#r-events').replaceChildren(...(x.events||[]).map(e=>{const li=el('li');li.append(el('time',when(e.at),'muted'),document.createTextNode(' '+(e.actor==='examiner'?'بصير: ':e.actor==='reviewer'?'برهان: ':'')+e.label));return li;}));
}
// in Raqeeb's window, print saves a PDF to ~/Downloads and says where
document.addEventListener('raqeeb-pdf',e=>{$('#r-print').textContent='حُفظ PDF في: '+e.detail;});
document.addEventListener('DOMContentLoaded',()=>{$('#r-print').addEventListener('click',()=>window.print());load();});
