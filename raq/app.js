const $=s=>document.querySelector(s), buttons=[...document.querySelectorAll('button[data-mode]')];
const ICON={pass:'✓',fail:'✕',review:'!'};
const FIELD={names:'الأسماء',count:'العدد',total:'الإجمالي',validation:'رسالة التحقق'};
function el(tag,text,cls){const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;}
function fmt(v){return v==null?'غير متاح':Array.isArray(v)?(v.length?v.join('، '):'(لا شيء)'):(v===''?'(فارغ)':String(v));}
function clock(iso){const d=new Date(iso);return isNaN(d)?'':d.toLocaleTimeString('ar-SA-u-nu-latn',{hour12:false});}
function chip(code,label){const c=el('span',null,'chip '+code);c.append(el('b',ICON[code],null),el('span',label));return c;}
function personas(actor){
 for(const name of ['examiner','reviewer']){
  const on=actor===name;$('#'+name).classList.toggle('active',on);$('#'+name).setAttribute('aria-busy',String(on));
 }
}
let liveSeq=0;
const WHO={examiner:'الفاحص',reviewer:'المراجع'};
function live(data,id){
 if(!data.live||data.live.seq===liveSeq||data.state!=='running')return;
 const first=$('#live-card').hidden;liveSeq=data.live.seq;$('#live-card').hidden=false;
 if(first)$('#live-card').scrollIntoView({block:'start',behavior:'smooth'});
 $('#live-who').textContent='· '+(WHO[data.live.actor]||'');
 $('#live').src='/api/run/'+id+'/live?'+liveSeq;
}
function show(data,id){
 live(data,id);
 $('#events').replaceChildren(...data.events.map(e=>{const li=el('li');li.append(el('time',clock(e.at)),el('span',' '+e.label));return li;}));
 personas(data.events.at(-1)?.actor);
 if(data.state==='error')throw Error((data.events.at(-1)||{}).label||'لم يكتمل التشغيل.');
 if(data.state!=='done')return;
 const r=data.result;
 $('#result').hidden=false;
 $('#verdict').replaceChildren(el('span','النتيجة: '),chip(r.status,r.status_label));
 $('#cases').replaceChildren(...r.review.map((a,i)=>{
  const li=el('li',null,'case '+a.status), head=el('div',null,'case-head');
  head.append(chip(a.status,a.label),el('strong',r.cases[i].label));
  const link=el('a','صورة الدليل');link.href='/api/run/'+id+'/'+a.evidence;head.append(link);
  const t=el('table'),hr=el('tr');['الحقل','المتوقع','الفاحص','المراجع'].forEach(h=>hr.append(el('th',h)));t.append(hr);
  for(const f of a.fields){const tr=el('tr');[FIELD[f.field]||f.field,fmt(f.expected),fmt(f.examiner),fmt(f.reviewer)].forEach(v=>tr.append(el('td',v)));t.append(tr);}
  li.append(head,t);if(!a.evidence_valid)li.append(el('p','بصمة الصورة لا تطابق التقرير','warn'));return li;
 }));
 $('#download').href='/api/run/'+id+'/report.json';
 $('#status').textContent='اكتمل التشغيل';
}
async function readError(response){try{return (await response.json()).error;}catch{return 'تعذّر الاتصال بلوحة رقيب ('+response.status+')';}}
for(const b of buttons)b.addEventListener('click',async()=>{
 buttons.forEach(x=>x.disabled=true);
 $('#result').hidden=true;$('#events').replaceChildren();liveSeq=0;$('#live-card').hidden=true;$('#status').textContent='يجري الآن…';
 try{
  const response=await fetch('/api/run?mode='+b.dataset.mode,{method:'POST'});
  if(!response.ok)throw Error(await readError(response));
  const {id}=await response.json();
  for(let i=0;i<200;i++){
   const res=await fetch('/api/run/'+id);if(!res.ok)throw Error(await readError(res));
   const payload=await res.json();show(payload,id);
   if(payload.state==='done')return;
   await new Promise(r=>setTimeout(r,350));
  }
  throw Error('لم يصل التقرير خلال المهلة');
 }catch(e){$('#status').textContent=e.message;personas(null);}finally{buttons.forEach(x=>x.disabled=false);}
});
fetch('/api/info').then(r=>r.ok?r.json():null).then(i=>{if(i&&i.engine==='browser-use')$('#engine-note').textContent='الفاحص نموذج '+i.model+' عبر browser-use خلف بوابة السياسات؛ المراجع والحكم حتميان ومحليان.';}).catch(()=>{});
