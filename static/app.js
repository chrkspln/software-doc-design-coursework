'use strict';
const content = document.querySelector('#content');
const modal = document.querySelector('#modal');
const state = {me:null, page:'', documentTab:'insurance-policies', rows:[], next:null, previous:null};
const labels = {
  SERVICEABLE:'Справний', NEEDS_REPAIR:'Потребує ремонту', IN_MAINTENANCE:'На ТО',
  PLANNED:'Заплановано', IN_PROGRESS:'У рейсі', COMPLETED:'Завершено', CANCELLED:'Скасовано',
  FUEL:'Паливо', REPAIR:'Ремонт / ТО', INSURANCE:'Страхування', FIT:'Придатний', UNFIT:'Непридатний',
  PASSED:'Пройдено', FAILED:'Не пройдено', DUE_SOON:'Наближається строк', DUE:'Настав строк', OVERDUE:'Прострочено', OK:'Чинний',
};
const e = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const date = value => value ? new Date(value.length===10 ? value+'T12:00:00' : value).toLocaleString('uk-UA', {timeZone:'Europe/Kyiv',year:'numeric',month:'2-digit',day:'2-digit',...(value.length>10?{hour:'2-digit',minute:'2-digit'}:{})}) : '—';
const money = value => new Intl.NumberFormat('uk-UA',{style:'currency',currency:'UAH'}).format(Number(value));
const badge = value => `<span class="badge ${['SERVICEABLE','COMPLETED','FIT','PASSED','OK'].includes(value)?'green':['IN_PROGRESS'].includes(value)?'blue':['DUE_SOON','DUE','IN_MAINTENANCE'].includes(value)?'amber':['OVERDUE','NEEDS_REPAIR','FAILED','UNFIT'].includes(value)?'red':''}">${e(labels[value]||value)}</span>`;
const button = (action,label,id='',classes='') => `<button type="button" class="${classes}" data-action="${action}" data-id="${e(id)}">${label}</button>`;
const empty = text => `<div class="empty">${e(text||'Записів ще немає. Створіть перший запис, щоб почати роботу.')}</div>`;
const pageHeading = (title,description,action='') => `<div class="page-heading"><div><div class="eyebrow">АВТОПАРК ПІДПРИЄМСТВА</div><h1>${e(title)}</h1><p>${e(description)}</p></div>${action}</div>`;

async function api(path, options={}) {
  let url = path.startsWith('/api/') ? path : '/api/v1/'+path;
  if (path.startsWith('http')) {
    const parsed = new URL(path);
    if (parsed.origin!==location.origin) throw new Error('Некоректна адреса сторінки.');
    url = parsed.pathname+parsed.search;
  }
  const csrf = document.querySelector('[name=csrfmiddlewaretoken]')?.value;
  const response = await fetch(url,{credentials:'same-origin',...options,headers:{'Content-Type':'application/json','X-CSRFToken':csrf,...options.headers}});
  const result = await response.json().catch(()=>({message:'Сервер повернув неочікувану відповідь.'}));
  if (!response.ok) {
    let details = result.fields && typeof result.fields==='object' ? Object.entries(result.fields).map(([k,v])=>`${k}: ${typeof v==='object'?JSON.stringify(v):v}`).join('\n') : '';
    const err = new Error([result.message,details].filter(Boolean).join('\n'));
    err.status=response.status;
    throw err;
  }
  return result;
}
async function all(resource) {
  let next=resource, rows=[];
  while(next) {const data=await api(next);rows.push(...data.results);next=data.next;}
  return rows;
}
let toastTimer;
function toast(message) {
  const node=document.querySelector('#toast');node.textContent=message;node.hidden=false;
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>node.hidden=true,7000);
}
function showModal(title,html) {
  document.querySelector('#modal-title').textContent=title;
  document.querySelector('#modal-content').innerHTML=html;
  if (!modal.open) modal.showModal();
}
document.querySelector('#close-modal').onclick=()=>modal.close();
modal.addEventListener('click',ev=>{if(ev.target===modal)modal.close();});

