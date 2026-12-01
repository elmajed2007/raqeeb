const $=s=>document.querySelector(s), buttons=[...document.querySelectorAll('button[data-mode]')];
const ICON={pass:'✓',fail:'✕',review:'!'};
const FIELD={names:'الأسماء',count:'العدد',total:'الإجمالي',validation:'رسالة التحقق'};
function el(tag,text,cls){const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;}
function fmt(v){return v==null?'غير متاح':Array.isArray(v)?(v.length?v.join('، '):'(لا شيء)'):(v===''?'(فارغ)':String(v));}
function clock(iso){const d=new Date(iso);return isNaN(d)?'':d.toLocaleTimeString('ar-SA-u-nu-latn',{hour12:false});}
function chip(code,label){const c=el('span',null,'chip '+code);c.append(el('b',ICON[code],null),el('span',label));return c;}
function personas(actor){
 for(const name of ['examiner','reviewer']){$('#'+name).setAttribute('aria-busy',String(actor===name));}
}
// ---- Control room (BASEER / BURHAN): drawn from the real run; the stage bar is real buttons.
const tl=$('#timeline');
Room.STAGES.forEach((s,i)=>{const li=el('li'),b=el('button');b.type='button';b.disabled=true;
 b.append(el('i',String(i+1).padStart(2,'0')),el('span',s.ar,'stage-name'));b.addEventListener('click',()=>{Room.choose(i);});li.append(b);tl.append(li);});
function stage(d,hot,site){
 [...tl.children].forEach((li,i)=>{const b=li.firstChild,na=site&&Room.STAGES[i].k==='entry',done=d.done?true:i<d.idx,now=i===d.idx;
  li.className=(done?'done ':'')+(now?'now ':'')+(now&&hot?'hot':'')+(na?' na':'');
  b.title=na?'لا تنطبق: تدقيق الرابط قراءة فقط':'';
  b.querySelector('.stage-name').textContent=site&&Room.STAGES[i].k==='test'?'فحص الصفحة':Room.STAGES[i].ar;
  b.disabled=!(d.done&&done);if(now)b.setAttribute('aria-current','step');else b.removeAttribute('aria-current');});
}
Room.init(stage);
let liveSeq=0;
function live(data,id){
 if(!data.live||data.live.seq===liveSeq||data.state!=='running')return;
 liveSeq=data.live.seq;const url='/api/run/'+id+'/live?'+liveSeq,img=new Image();img.onload=()=>Room.frame(url);img.src=url;
}
function show(data,id){
 Room.update(data,id,data.state==='done'?'/api/run/'+id+'/report.json':null);live(data,id);
 $('#events').replaceChildren(...data.events.map(e=>{const li=el('li');li.append(el('time',clock(e.at)),el('span',' '+e.label));return li;}));
 personas(data.state==='running'?(data.live&&data.live.actor)||data.events.at(-1)?.actor:null);
 if(data.state==='error')throw Error((data.events.at(-1)||{}).label||'لم يكتمل التشغيل.');
 if(data.state!=='done')return;
 const r=data.result;
 $('#result').hidden=false;
 $('#verdict').replaceChildren(el('span','النتيجة: '),chip(r.status,r.status_label));
 $('#cases').replaceChildren(...r.review.map((a,i)=>{
  const li=el('li',null,'case '+a.status), head=el('div',null,'case-head');
  head.append(chip(a.status,a.label),el('strong',r.cases[i].label));
  const link=el('a','صورة الدليل');link.href='/api/run/'+id+'/'+a.evidence;head.append(link);
  const t=el('table'),hr=el('tr');[r.type==='site'?'الفحص':'الحقل',r.type==='site'?'القاعدة':'المتوقع','بصير (الفاحص)','برهان (المراجع)'].forEach(h=>hr.append(el('th',h)));t.append(hr);
  for(const f of a.fields){const tr=el('tr');[f.name||FIELD[f.field]||f.field,fmt(f.expected),fmt(f.examiner),fmt(f.reviewer)+(f.channel&&f.channel!=='ui'?' · من البيانات المخزّنة':'')].forEach(v=>tr.append(el('td',v)));t.append(tr);}
  li.append(head,t);if(!a.evidence_valid)li.append(el('p','بصمة الصورة لا تطابق التقرير','warn'));return li;
 }));
 $('#download').href='/api/run/'+id+'/report.json';$('#audit-md').href='/api/run/'+id+'/audit.md';$('#open-report').href='/report?id='+id;
 $('#status').textContent='اكتمل التشغيل';
}
async function readError(response){try{return (await response.json()).error;}catch{return 'تعذّر الاتصال بلوحة رقيب ('+response.status+')';}}
// ---- Runs: the built-in platform (normal/fault) or a real link (mode=url, read-only).
function begin(){
 buttons.forEach(x=>x.disabled=true);$('#audit-go').disabled=true;$('#platform-go').disabled=true;
 $('#result').hidden=true;$('#events').replaceChildren();liveSeq=0;Room.reset();$('#status').textContent='يجري الآن…';
}
async function follow(id){
 try{
  for(let i=0;i<400;i++){
   const res=await fetch('/api/run/'+id);if(!res.ok)throw Error(await readError(res));
   const payload=await res.json();show(payload,id);
   if(payload.state==='done')return;
   await new Promise(r=>setTimeout(r,350));
  }
  throw Error('لم يصل التقرير خلال المهلة');
 }catch(e){$('#status').textContent=e.message;personas(null);}finally{buttons.forEach(x=>x.disabled=false);$('#audit-go').disabled=false;$('#platform-go').disabled=false;}
}
async function start(path,init){
 begin();
 try{const response=await fetch(path,{method:'POST',...init});if(!response.ok)throw Error(await readError(response));
  const {id}=await response.json();await follow(id);}
 catch(e){$('#status').textContent=e.message;personas(null);buttons.forEach(x=>x.disabled=false);$('#audit-go').disabled=false;$('#platform-go').disabled=false;}
}
for(const b of buttons)b.addEventListener('click',()=>start('/api/run?mode='+b.dataset.mode));
$('#audit-form').addEventListener('submit',e=>{e.preventDefault();
 start('/api/run?mode=url',{headers:{'Content-Type':'application/json'},body:JSON.stringify({url:$('#target-url').value.trim()})});});
// ---- Platform audits (0.9): sign in, enter data, analyse; writing needs a fresh confirmation every run (ADR-003).
let PLATFORMS=[];
function loadPlatforms(){fetch('/api/platforms').then(r=>r.json()).then(j=>{PLATFORMS=j.platforms||[];
 $('#platform-select').replaceChildren(...PLATFORMS.map(p=>{const o=el('option',p.name+' · '+p.origin);o.value=p.id;return o;}));
 $('#platform-form').hidden=!PLATFORMS.length;}).catch(()=>{});}
loadPlatforms();
$('#platform-form').addEventListener('submit',e=>{e.preventDefault();
 const p=PLATFORMS.find(x=>x.id===$('#platform-select').value);if(!p)return;
 const go=confirm=>start('/api/run?mode=platform',{headers:{'Content-Type':'application/json'},body:JSON.stringify({platform:p.id,...(confirm?{confirm_write:true}:{})})});
 if(!p.writes)return go(false);
 const d=$('#write-confirm');$('#wc-check').checked=false;
 $('#wc-text').textContent='سيدخل بصير إلى '+p.origin+' بحسابك المحفوظ، ويُنشئ سجلات حقيقية ('+p.cases+' حالات) ثم يحلّلها. يُطلب هذا التأكيد في كل تشغيل ولا يُحفظ.';
 d.returnValue='';d.showModal();d.onclose=()=>{if(d.returnValue==='ok'&&$('#wc-check').checked)go(true);};});
async function loadSites(){const r=await fetch('/api/sites');const j=await r.json();renderSites(j.sites||[]);}
function renderSites(list){$('#sites').replaceChildren(...list.map(x=>{const li=el('li');li.append(el('code',x.origin),el('span',' · '+x.username+(x.password_saved?' · كلمة المرور محفوظة':' · بلا كلمة مرور')));
 const del=el('button','حذف','secondary small');del.type='button';del.addEventListener('click',()=>saveSite({origin:x.origin,delete:true}));li.append(del);return li;}));}
async function saveSite(body){const r=await fetch('/api/sites',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 const j=await r.json();if(!r.ok){$('#settings-status').textContent=j.error;return;}renderSites(j.sites);$('#site-pass').value='';
 $('#settings-status').textContent=body.delete?'حُذفت بيانات الدخول.':'حُفظت بيانات الدخول.';}
$('#site-save').addEventListener('click',()=>saveSite({origin:$('#site-origin').value.trim(),username:$('#site-user').value.trim(),password:$('#site-pass').value}));
// Raqeeb's own window starts link audits from its browser tab (with the logged-in session) and hands the run here.
window.raqeebFollow=(id,url)=>{begin();if(url)$('#target-url').value=url;follow(id);};
fetch('/api/info').then(r=>r.ok?r.json():null).then(i=>{if(i&&i.sign_key){$('#sign-key').value=i.sign_key;$('#sign-fp').textContent=i.sign_fingerprint;}if(i&&i.engine==='browser-use')$('#engine-note').textContent='الفاحص نموذج '+i.model+' عبر browser-use خلف بوابة السياسات؛ المراجع والحكم حتميان ومحليان.';}).catch(()=>{});

// ---- Settings: models, roles and keys are user settings, never constants. Keys are write-only from here.
const NAMES={anthropic:'Anthropic',openai:'OpenAI',google:'Google'};
const KINDS={anthropic:'Anthropic',openai:'OpenAI',google:'Google Gemini','openai-compatible':'متوافق مع OpenAI'};
let S=null;  // the settings as last loaded
function slug(name,taken){let b=(name.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'')||'model').slice(0,30),id=b,i=2;while(taken.has(id))id=b+'-'+i++;return id;}
async function loadSettings(){
 const r=await fetch('/api/settings');if(!r.ok)throw Error(await readError(r));const s=await r.json();S=s;
 renderConfig(s);loadSites();const f=$('#settings-form');
 f.engine.value=s.engine;f.show_examiner_window.checked=s.show_examiner_window;
 $('#key-backend').textContent=s.key_backend==='keyring'?'تُحفظ المفاتيح في حلقة مفاتيح النظام (GNOME Keyring).':'لا توجد حلقة مفاتيح متاحة؛ تُحفظ المفاتيح في ملف خاص بصلاحية 600.';
 $('#keys').replaceChildren(...s.providers.map(p=>{
  const k=s.keys[p],row=el('div',null,'key-row'),label=el('label',NAMES[p]);
  const input=el('input');input.type='password';input.name='key_'+p;input.dir='ltr';input.autocomplete='new-password';
  input.placeholder=k.saved?'محفوظ ••••'+k.last4+(k.source==='env'?' (من متغير البيئة)':'')+' — اكتب لاستبداله':'غير محفوظ — الصق المفتاح هنا';
  label.append(input);row.append(label);
  if(k.saved&&k.source!=='env'){const del=el('button','حذف','secondary small');del.type='button';del.dataset.del=p;row.append(del);}
  return row;}));
 renderModels(s);
}
function keyText(k,m){
 if(k&&k.saved)return 'مفتاح \u2066••••'+k.last4+'\u2069'+(k.source==='provider'?' (مفتاح المزوّد المشترك)':k.source==='env'?' (من متغير البيئة)':'');
 return m.kind==='openai-compatible'&&m.base_url.startsWith('http://')?'بلا مفتاح (نموذج على جهازك)':'لا مفتاح';
}
function renderModels(s){
 $('#models').replaceChildren(...(s.models.length?s.models.map(m=>{
  const li=el('li'),info=el('span',null,'grow'),k=s.model_keys[m.id];
  info.append(el('b',m.name),document.createTextNode(' · '+KINDS[m.kind]+' '),el('code',m.model+(m.base_url?' @ '+m.base_url:'')));
  const roles=[s.roles.examiner===m.id?'بصير':null,s.roles.review.includes(m.id)?'مراجعة':null].filter(Boolean);
  const st=el('span',keyText(k,m)+(roles.length?' · الدور: '+roles.join('، '):''),'st');
  const test=el('button','اختبار الاتصال','secondary small');test.type='button';test.dataset.test=m.id;
  const del=el('button','حذف','secondary small');del.type='button';del.dataset.delModel=m.id;
  li.append(info,st,test,del);return li;}):[el('li','لا نماذج بعد. أضف نموذجًا أدناه.','st')]));
 const sel=$('#examiner-model');sel.replaceChildren(el('option','— لا نموذج —'),...s.models.map(m=>{const o=el('option',m.name+' · '+m.model);o.value=m.id;return o;}));
 sel.options[0].value='';sel.value=s.roles.examiner||'';
 $('#review-models').replaceChildren(...(s.models.length?s.models.map(m=>{
  const l=el('label',null,'opt'),c=el('input');c.type='checkbox';c.name='review_model';c.value=m.id;c.checked=s.roles.review.includes(m.id);
  const t=el('span');t.append(el('b',m.name),document.createTextNode(KINDS[m.kind]+' · '+m.model));l.append(c,t);return l;}):[el('p','أضف نماذج في القسم 02 ثم اخترها هنا.','muted')]));
}
// Current configuration, always visible above the room; each chip opens its settings section.
function renderConfig(s){
 const lead=s.models.find(m=>m.id===s.roles.examiner),k=(lead&&s.model_keys[lead.id])||{},ai=s.engine==='browser-use',saved=Object.values(s.keys).filter(x=>x.saved).length;
 const chips=[
  ['set-engine','الفاحص (بصير)',ai?'نموذج ذكاء اصطناعي · الروابط حتمية':'حتمي · Playwright',ai],
  ['set-model','النماذج',s.models.length+' نموذج'+(ai?' · بصير: '+((s.models.find(m=>m.id===s.roles.examiner)||{}).name||'لم يُحدَّد'):''),ai&&!s.roles.examiner],
  ['set-keys','مفاتيح المزوّدين',saved?saved+' محفوظ':'لا مفاتيح',ai&&lead&&!k.saved&&!(lead.base_url||'').startsWith('http://')],
  ['set-browser','المتصفح',s.show_examiner_window?'نافذة ظاهرة + بث حي':'بث حي داخل الغرفة'],
  ['set-target','المنصة المستهدفة','روابط · منصات بالدخول'],['set-sites','بيانات الدخول','المنصات المحفوظة'],
  ['set-review','المراجعة بالنماذج',s.roles.review.length?s.roles.review.length+' نموذج':'غير مُعدّة']];
 $('#config').replaceChildren(...chips.map(([id,k2,v,warn])=>{const b=el('button',null,'chip-cfg'+(warn===true&&(id==='set-model'||id==='set-keys')?' warn':''));b.type='button';
  b.append(el('small',k2),el('b',v));b.addEventListener('click',()=>showSettings(true,id));return b;}));
}
let lastFocus=null;
function showSettings(open,section){
 const d=$('#settings');d.hidden=!open;$('#scrim').hidden=!open;$('#open-settings').setAttribute('aria-expanded',String(open));
 document.body.classList.toggle('drawer-open',open);
 if(open){lastFocus=document.activeElement;$('#settings-status').textContent='';d.focus();
  loadSettings().then(()=>{if(section){const f=$('#'+section);f.scrollIntoView({block:'start'});f.classList.add('flash');setTimeout(()=>f.classList.remove('flash'),1200);}})
   .catch(e=>$('#settings-status').textContent=e.message);}
 else if(lastFocus)lastFocus.focus();
}
$('#scrim').addEventListener('click',()=>showSettings(false));
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('#settings').hidden)showSettings(false);});
async function saveSettings(body){
 const r=await fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 if(!r.ok)throw Error(await readError(r));
}
$('#open-settings').addEventListener('click',()=>showSettings($('#settings').hidden));
fetch('/api/settings').then(r=>r.ok?r.json():null).then(x=>{if(x)renderConfig(x);}).catch(()=>{});
$('#close-settings').addEventListener('click',()=>showSettings(false));
$('#keys').addEventListener('click',async e=>{
 const p=e.target.dataset&&e.target.dataset.del;if(!p)return;
 try{await saveSettings({keys:{[p]:null}});await loadSettings();$('#settings-status').textContent='حُذف مفتاح '+NAMES[p]+'.';}catch(err){$('#settings-status').textContent=err.message;}
});
function engineNote(i){$('#engine-note').textContent=i.engine==='browser-use'?'الفاحص نموذج '+(i.model||'لم يُحدَّد')+' عبر browser-use خلف بوابة السياسات؛ المراجع والحكم حتميان ومحليان.':'محلي فقط؛ لا يتصل بمنصات خارجية أو نماذج ذكاء اصطناعي.';}
async function saveModels(models,extra){await saveSettings({models,roles:rolesFor(models),...(extra||{})});await loadSettings();
 fetch('/api/info').then(r=>r.json()).then(engineNote).catch(()=>{});}
function rolesFor(models){const ids=new Set(models.map(m=>m.id)),f=$('#settings-form');
 const review=[...f.querySelectorAll('input[name=review_model]:checked')].map(c=>c.value).filter(id=>ids.has(id));
 const ex=$('#examiner-model').value;return {examiner:ids.has(ex)?ex:'',review};}
$('#m-kind').addEventListener('change',()=>{$('#m-base-row').hidden=$('#m-kind').value!=='openai-compatible';});
$('#m-add').addEventListener('click',async()=>{
 const name=$('#m-name').value.trim(),kind=$('#m-kind').value,model=$('#m-model').value.trim(),key=$('#m-key').value.trim();
 if(!name||!model){$('#settings-status').textContent='اكتب الاسم ومعرّف النموذج.';return;}
 const entry={id:slug(name,new Set(S.models.map(m=>m.id))),name,kind,model};
 if(kind==='openai-compatible')entry.base_url=$('#m-base').value.trim();
 try{await saveModels([...S.models,entry],key?{model_keys:{[entry.id]:key}}:{});
  for(const i of ['#m-name','#m-model','#m-key','#m-base'])$(i).value='';$('#add-model').open=false;
  $('#settings-status').textContent='أُضيف «'+name+'». اختبر الاتصال، ثم اختر دوره.';}
 catch(err){$('#settings-status').textContent=err.message;}
});
$('#models').addEventListener('click',async e=>{
 const t=e.target;if(!t.dataset)return;
 if(t.dataset.delModel){const m=S.models.find(x=>x.id===t.dataset.delModel);
  try{await saveModels(S.models.filter(x=>x.id!==m.id));$('#settings-status').textContent='حُذف «'+m.name+'» ومفتاحه.';}catch(err){$('#settings-status').textContent=err.message;}}
 if(t.dataset.test){const st=t.parentElement.querySelector('.st');t.disabled=true;st.textContent='يجري الاختبار…';st.className='st';
  try{const r=await fetch('/api/models/test',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:t.dataset.test})});
   const x=await r.json();st.textContent=x.ok?'متصل ✓ ردّ النموذج: '+x.reply:'تعذّر: '+(x.error||'خطأ');st.className='st '+(x.ok?'ok':'bad');}
  catch(err){st.textContent='تعذّر: '+err.message;st.className='st bad';}finally{t.disabled=false;}}
});
$('#settings-form').addEventListener('submit',async e=>{
 e.preventDefault();const f=e.target,keys={};
 for(const i of f.querySelectorAll('#keys input[type=password]'))if(i.value.trim())keys[i.name.slice(4)]=i.value.trim();
 try{
  await saveSettings({engine:f.engine.value,show_examiner_window:f.show_examiner_window.checked,roles:rolesFor(S.models),keys});
  await loadSettings();$('#settings-status').textContent='حُفظت الإعدادات وتسري على التشغيل التالي.';
  engineNote(await (await fetch('/api/info')).json());
 }catch(err){$('#settings-status').textContent=err.message;}
});
