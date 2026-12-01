'use strict';
// Reports dashboard (0.12): every run on disk, verified and re-judged by the server (history.py). Text only via
// textContent; no inline script or style (CSP).
const $=s=>document.querySelector(s);
function el(tag,text,cls){const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;}
const SVG='http://www.w3.org/2000/svg';
function sv(tag,attrs){const n=document.createElementNS(SVG,tag);for(const k in attrs)n.setAttribute(k,attrs[k]);return n;}
const STATUS={pass:'ناجح',fail:'لا يطابق التوقعات',review:'يحتاج مراجعة',error:'توقّف قبل الحكم',tampered:'لا يُتحقق من توقيعه'};
// stack order bottom→top; colours validated for this dark surface (dataviz validator: all checks pass)
const SERIES=[['fail','لا يطابق التوقعات'],['pass','ناجح'],['review','يحتاج مراجعة']];
const NUM=new Intl.NumberFormat('ar-SA-u-nu-latn');
let RUNS=[];

function day(iso){return iso?iso.slice(0,10):'';}
function when(iso){if(!iso)return '—';const d=new Date(iso);return d.toLocaleDateString('ar-SA-u-nu-latn-ca-gregory',{year:'numeric',month:'short',day:'numeric'})+' · '+d.toLocaleTimeString('ar-SA-u-nu-latn',{hour:'2-digit',minute:'2-digit'});}
function dur(s){if(s==null)return '—';return s<60?NUM.format(Math.round(s))+' ث':NUM.format(Math.floor(s/60))+' د '+NUM.format(Math.round(s%60))+' ث';}
function chip(code,label){return el('span',label||STATUS[code]||code,'chip '+code);}

function kpis(runs){
 const done=runs.filter(r=>['pass','fail','review'].includes(r.status));
 const pass=done.filter(r=>r.status==='pass').length,defects=done.reduce((a,r)=>a+(r.defects||0),0);
 const last=runs[0];
 const tiles=[
  ['عدد الفحوص',NUM.format(runs.length),done.length+' بحكم · '+runs.filter(r=>r.status==='error').length+' متوقف'],
  ['نسبة الفحوص الناجحة',done.length?NUM.format(Math.round(100*pass/done.length))+'٪':'—',NUM.format(pass)+' من '+NUM.format(done.length)+' فحصًا بحكم'],
  ['عيوب مؤكَّدة',NUM.format(defects),'حقول اتفق بصير وبرهان على مخالفتها المرجع'],
  ['تحتاج مراجعة',NUM.format(done.filter(r=>r.status==='review').length),'فحوص اختلفت فيها القراءتان أو نقص فيها دليل'],
  ['آخر فحص',last?when(last.started_at):'—',last?last.name+' · '+(STATUS[last.status]||''):'لا فحوص بعد'],
 ];
 if(runs.some(r=>r.status==='tampered'))tiles.push(['تقارير لا يُتحقق منها',NUM.format(runs.filter(r=>r.status==='tampered').length),'عُدّلت بعد إصدارها أو وُقّعت بمفتاح آخر']);
 $('#kpis').replaceChildren(...tiles.map(([k,v,n])=>{const t=el('div',null,'kpi');t.append(el('span',k,'k'),el('b',v,'v'),el('span',n,'n'));return t;}));
}

function chart(runs){
 const done=runs.filter(r=>['pass','fail','review'].includes(r.status)&&r.started_at);
 $('#legend').replaceChildren(...SERIES.slice().reverse().map(([c,l])=>{const i=el('span',null,'lg');i.append(el('i',null,'sw sw-'+c),document.createTextNode(l));return i;}));
 const stopped=runs.filter(r=>r.status==='error').length;
 $('#chart-note').textContent=(stopped?'التشغيلات المتوقفة قبل الحكم ('+NUM.format(stopped)+') لا تظهر في الرسم؛ تجدها في الجدول. ':'')+'آخر 30 يومًا فيها فحوص.';
 const box=$('#chart');box.replaceChildren();
 if(!done.length){box.append(el('p','لا فحوص بحكم بعد. شغّل أول فحص من غرفة العمليات.','muted'));return;}
 const byDay=new Map();
 for(const r of done){const d=day(r.started_at);if(!byDay.has(d))byDay.set(d,{pass:0,fail:0,review:0});byDay.get(d)[r.status]++;}
 const days=[...byDay.keys()].sort().slice(-30);
 const W=Math.max(320,box.clientWidth||900),H=220,P={t:12,r:8,b:28,l:36},iw=W-P.l-P.r,ih=H-P.t-P.b;
 const max=Math.max(...days.map(d=>{const v=byDay.get(d);return v.pass+v.fail+v.review;}));
 const step=Math.max(1,Math.ceil(max/4)),top=step*Math.ceil(max/step);
 const y=v=>P.t+ih-ih*v/top,slot=iw/days.length,bw=Math.min(36,Math.max(6,slot*0.6));
 const svg=sv('svg',{viewBox:`0 0 ${W} ${H}`,width:'100%',height:H,role:'img','aria-label':'الفحوص يوميًا حسب الحكم'});
 for(let v=0;v<=top;v+=step){svg.append(sv('line',{x1:P.l,x2:W-P.r,y1:y(v),y2:y(v),class:'grid'}));const t=sv('text',{x:P.l-6,y:y(v)+4,class:'tick','text-anchor':'end'});t.textContent=NUM.format(v);svg.append(t);}
 // time runs right-to-left in Arabic: the latest day sits at the left edge, like the text it sits under
 days.forEach((d,i)=>{
  const v=byDay.get(d),cx=W-P.r-slot*(i+.5);let acc=0;const g=sv('g',{class:'bar',tabindex:'0'});
  const parts=SERIES.filter(([c])=>v[c]);
  parts.forEach(([c],j)=>{const y0=y(acc),y1=y(acc+v[c]);acc+=v[c];
   const h=Math.max(0,y0-y1-(j<parts.length-1?2:0)),last=j===parts.length-1;  // 2px surface gap between segments
   g.append(sv('path',{d:last?`M${cx-bw/2} ${y0}V${y0-h+4}q0 -4 4 -4h${bw-8}q4 0 4 4V${y0}Z`:`M${cx-bw/2} ${y0}V${y0-h}h${bw}V${y0}Z`,class:'seg seg-'+c}));});
  g.append(sv('rect',{x:cx-slot/2,y:P.t,width:slot,height:ih,class:'hit'}));
  const tipText=`${new Date(d+'T12:00:00').toLocaleDateString('ar-SA-u-nu-latn-ca-gregory',{weekday:'short',month:'short',day:'numeric'})}\n`+
   SERIES.slice().reverse().map(([c,l])=>l+': '+NUM.format(v[c])).join('\n');
  const show=e=>{const t=$('#tip');t.textContent=tipText;t.hidden=false;const b=g.getBoundingClientRect();t.style.left=Math.round(b.left+b.width/2+window.scrollX)+'px';t.style.top=Math.round(b.top+window.scrollY-8)+'px';};
  const hide=()=>{$('#tip').hidden=true;};
  g.addEventListener('pointerenter',show);g.addEventListener('pointerleave',hide);g.addEventListener('focus',show);g.addEventListener('blur',hide);
  svg.append(g);
  if(days.length<=12||i%Math.ceil(days.length/12)===0){const t=sv('text',{x:cx,y:H-8,class:'tick','text-anchor':'middle'});t.textContent=new Date(d+'T12:00:00').toLocaleDateString('ar-SA-u-nu-latn-ca-gregory',{month:'numeric',day:'numeric'});svg.append(t);}
 });
 svg.append(sv('line',{x1:P.l,x2:W-P.r,y1:y(0),y2:y(0),class:'axis'}));
 box.append(svg);
}

function targets(runs){
 const by=new Map();
 for(const r of runs){const k=r.type+'|'+r.name;if(!by.has(k))by.set(k,[]);by.get(k).push(r);}
 const head=el('tr');['الهدف','النوع','الفحوص','آخر حكم','العيوب المؤكَّدة في آخر فحص','آخر فحص'].forEach(h=>head.append(el('th',h)));
 const rows=[...by.values()].map(list=>{const last=list[0],tr=el('tr');
  const name=el('td');name.append(el('b',last.name));
  const st=el('td');st.append(chip(last.status,last.status_label));
  tr.append(name,el('td',last.type_label),el('td',NUM.format(list.length)),st,el('td',last.defects!=null?NUM.format(last.defects):'—'),el('td',when(last.started_at)));return tr;});
 const thead=el('thead');thead.append(head);const tb=el('tbody');tb.append(...rows);
 $('#targets').replaceChildren(thead,tb);
 if(!rows.length)$('#targets').replaceChildren(el('caption','لا فحوص بعد.','muted'));
}

function table(){
 const t=$('#f-type').value,s=$('#f-status').value,q=$('#f-q').value.trim().toLowerCase();
 const list=RUNS.filter(r=>(!t||r.type===t)&&(!s||r.status===s)&&(!q||(r.name||'').toLowerCase().includes(q)||(r.target||'').toLowerCase().includes(q)));
 $('#f-count').textContent=NUM.format(list.length)+' من '+NUM.format(RUNS.length);
 const head=el('tr');['التاريخ','النوع','الهدف','الحكم','الحالات (نجح · فشل · مراجعة)','عيوب مؤكَّدة','المدة','برهان',''].forEach(h=>head.append(el('th',h)));
 const rows=list.map(r=>{const tr=el('tr');
  const st=el('td');st.append(chip(r.status,r.status_label));if(r.message)st.append(el('div',r.message,'muted'));if(r.problem)st.append(el('div',r.problem,'muted'));
  const cases=r.cases!=null?NUM.format(r.passed)+' · '+NUM.format(r.failed)+' · '+NUM.format(r.review)+' من '+NUM.format(r.cases):'—';
  const open=el('td');if(r.status!=='tampered'){const a=el('a','فتح التقرير');a.href='/report?id='+r.id;open.append(a);}
  tr.append(el('td',when(r.started_at)),el('td',r.type_label),el('td',r.name),st,el('td',cases),el('td',r.defects!=null?NUM.format(r.defects):'—'),
   el('td',dur(r.seconds)),el('td',r.status==='error'||r.status==='tampered'?'—':r.independent?'بيانات مخزّنة + متصفح':'متصفح مستقل'),open);return tr;});
 const thead=el('thead');thead.append(head);const tb=el('tbody');tb.append(...rows);
 $('#runs').replaceChildren(thead,tb);
 if(!rows.length)$('#runs').append(el('caption',RUNS.length?'لا فحوص تطابق التصفية.':'لا فحوص بعد. شغّل أول فحص من غرفة العمليات.','muted'));
}

async function load(){
 try{const r=await fetch('/api/runs');if(!r.ok)throw Error('HTTP '+r.status);const x=await r.json();RUNS=x.runs;
  kpis(RUNS);chart(RUNS);targets(RUNS);table();
  $('#sign-note').textContent='كل التقارير موقّعة ببصمة مفتاح هذا الجهاز: '+x.sign_fingerprint+(x.running?' · يجري الآن فحص؛ يظهر هنا حين ينتهي.':'');
 }catch(e){$('#kpis').replaceChildren(el('p','تعذّر تحميل التقارير: '+e.message,'warn'));}
}
for(const id of ['#f-type','#f-status'])document.addEventListener('DOMContentLoaded',()=>$(id).addEventListener('change',table));
document.addEventListener('DOMContentLoaded',()=>{$('#f-q').addEventListener('input',table);load();
 let w=0;window.addEventListener('resize',()=>{clearTimeout(w);w=setTimeout(()=>chart(RUNS),150);});});
