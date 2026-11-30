const $=s=>document.querySelector(s);
const key='raq-fixture-'+(new URLSearchParams(location.search).get('mode')==='fault'?'fault':'normal');
let rows=JSON.parse(sessionStorage.getItem(key)||'[]');
function render(){
 $('#list').replaceChildren(...rows.map((row,i)=>{const e=document.createElement('li');if(!i)e.dataset.id='first';e.textContent=row.name;return e;}));
 $('#count').textContent=rows.length;
 $('#total').textContent=rows.reduce((sum,row,i)=>sum+(key.endsWith('fault')&&i===1?0:row.value),0);
}
$('#form').addEventListener('submit',e=>{
 e.preventDefault();
 const name=$('#name').value.trim(),value=Number($('#value').value);
 $('#error').textContent='';
 if(!name){$('#error').textContent='اسم المشروع مطلوب';return;}
 if(!Number.isSafeInteger(value)||value<1){$('#error').textContent='قيمة المشروع مطلوبة';return;}
 rows.push({name,value});sessionStorage.setItem(key,JSON.stringify(rows));e.target.reset();render();
});
render();
