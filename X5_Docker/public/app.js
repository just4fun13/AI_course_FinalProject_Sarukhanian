'use strict';
const D=window.X5DATA;
const GROUP_NAMES = {
    "749c619457": "Алкогольная продукция",
    "63852cb2ab": "Табачные изделия*",
    "a2963967ff": "Пакеты и упаковка*",
    "14d373dff5": "Безалкогольные напитки*",
    "52f13dac0c": "Хлебобулочные изделия*",
    "034aca0659": "Овощи и фрукты*",
    "703f4b6eb0": "Кондитерские изделия*",
    "f2333c90fb": "Мясная продукция*",
    "ed2ad1797c": "Молочная продукция*",
    "ad2b2e17d2": "Бакалея*",
    "c2a3ea8d5e": "Полуфабрикаты*"
};

function getGroupName(code) {
    return GROUP_NAMES[code] || code;
}
const el=id=>document.getElementById(id);
const fmt=(n,d=0)=>Number.isFinite(n)?n.toLocaleString('ru-RU',{minimumFractionDigits:d,maximumFractionDigits:d}):'—';
const signed=(n,d=1)=>(n>0?'+':'')+fmt(n,d);
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function options(id,values){for(const v of values)el(id).add(new Option(v,v));}
function table(id,headers,rows){el(id).innerHTML='<div class="scroll"><table><thead><tr>'+headers.map(h=>'<th scope="col">'+esc(h)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';}
function metric(title,value){return '<div class="metric"><small>'+esc(title)+'</small><strong>'+esc(value)+'</strong></div>';}
function shop(){
 const sex=el('sex').value,age=el('age').value,ok=r=>(sex==='Все'||r.gender===sex)&&(age==='Все'||r.age_band===age);
 const rows=D.receipts.filter(ok),sum=key=>rows.reduce((s,r)=>s+r[key],0),n=sum('buyers');
 el('shopMetrics').innerHTML=metric('Покупатели',fmt(n))+metric('Оплаченные чеки',fmt(sum('receipts')))+metric('Средний чек',fmt(sum('amount')/sum('receipts'),2)+' ₽');
 const counts=new Map();for(const r of D.groups.filter(ok))counts.set(r.group_code,(counts.get(r.group_code)||0)+r.group_buyers);
 const ranked=[...counts].sort((a,b)=>b[1]-a[1]).slice(0,Number(el('limit').value));
table(
    'shopTable',
    ['Товарная группа', 'Покупатели', 'Охват'],
    ranked.map(([k,v]) => [
        esc(getGroupName(k)),
        fmt(v),
        '<span class="bar"><i style="width:' +
        Math.min(100,100*v/n) +
        '%"></i></span>' + fmt(100*v/n,1) + '%'
    ])
);}
function effect(a){return 100*(a[3]/a[2]-a[1]/a[0]);}
function sms(){
 const key=el('dimension').value;el('categoryLabel').hidden=key!=='category';
 const opts=key==='category'?[['Покупали',D.category[el('code').value][0]],['Без покупки',D.category[el('code').value][1]]]:
 (key==='age_band'?D.ages:key==='gender'?D.sex:Object.keys(D.sms.check)).filter(k=>D.sms[key][k]).map(k=>[k,D.sms[key][k]]);
el('smsTitle').textContent=key==='category'?'Категория '+el('code').value:'Отклик по сегментам';
 el('smsCaption').textContent=key==='check'?'Границы квартилей среднего чека, ₽: '+D.edges.map(n=>fmt(n,2)).join(' · '):'Train · '+fmt(D.train)+' клиентов. Эффект измеряется в процентных пунктах.';
 table('smsTable',['Сегмент','Контроль, N','SMS, N','Контроль, %','SMS, %','Эффект, п. п.'],opts.map(([k,a])=>[esc(k),fmt(a[0]),fmt(a[2]),fmt(100*a[1]/a[0],2),fmt(100*a[3]/a[2],2),signed(effect(a),2)]));
}
function campaign(){
 const pct=Number(el('pct').value),r=D.curves.find(x=>x.pct===pct);
 el('pctLabel').textContent=pct+'%';el('audience').textContent='Выбрано '+fmt(r.model[0]+r.model[2])+' из '+fmt(D.val)+' клиентов. Случайный ориентир оценён по всей validation.';
 table('curveTable',['Стратегия','Эффект, п. п.','Доп. покупателей / 1 000 SMS'],[['Логистическая модель',r.model],['Правило по числу чеков',r.rule],['Случайный ориентир',r.all]].map(([k,a])=>[k,fmt(effect(a),2),fmt(effect(a)*10,1)]));
 table('testTable',['Показатель','На 1 000 SMS','95%-й интервал'],[['Эффект SMS у выбранных моделью','58,1','36,6 … 80,2'],['Выигрыш к случайному отбору','+24,9','+6,2 … +44,5'],['Выигрыш к правилу по чекам','+7,5','−16,8 … +31,6']]);
}
function openTab(key){for(const k of ['shop','sms','campaign'])el(k).hidden=k!==key;document.querySelectorAll('nav button').forEach(b=>{b.classList.toggle('active',b.dataset.tab===key);b.setAttribute('aria-pressed',String(b.dataset.tab===key));});}
options('sex',['Все',...D.sex]);options('age',['Все',...D.ages]);
for (const code of Object.keys(D.category).sort(
    (a,b) => getGroupName(a).localeCompare(getGroupName(b),'ru')
)) {
    el('code').add(
        new Option(getGroupName(code), code)
    );
}if(D.category['14d373dff5'])el('code').value='14d373dff5';
for(const id of ['sex','age','limit'])el(id).onchange=shop;
for(const id of ['dimension','code'])el(id).onchange=sms;
el('pct').oninput=campaign;document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>openTab(b.dataset.tab));shop();sms();campaign();openTab('shop');
