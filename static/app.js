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
const operationLabels = {
  'trip.planned':'Рейс заплановано', 'trip.replanned':'Рейс переплановано',
  'trip.started':'Рейс розпочато', 'trip.completed':'Рейс завершено', 'trip.cancelled':'Рейс скасовано',
  'maintenance.planned':'ТО заплановано', 'maintenance.updated':'План ТО змінено',
  'maintenance.started':'ТО розпочато', 'maintenance.completed':'ТО завершено', 'maintenance.cancelled':'ТО скасовано',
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

function table(rows, columns, actions=null) {
  if (!rows.length) return empty();
  return `<div class="table-wrap"><table><thead><tr>${columns.map(c=>`<th>${e(c[0])}</th>`).join('')}${actions?'<th>Дії</th>':''}</tr></thead><tbody>${rows.map(r=>`<tr>${columns.map(c=>`<td>${c[1](r)}</td>`).join('')}${actions?`<td><div class="row-actions">${actions(r)}</div></td>`:''}</tr>`).join('')}</tbody></table></div>`;
}
const tripColumns = [
 ['Маршрут',r=>`<strong>${e(r.route_origin)}</strong><span class="route-arrow">→</span>${e(r.route_destination)}`],
 ['Автомобіль',r=>e(r.vehicle_name||r.vehicle)],['Водій',r=>e(r.driver_name||state.me.driver?.full_name||'')],
 ['Плановий виїзд',r=>date(r.planned_start_at)],['Стан',r=>badge(r.status)],['Пробіг',r=>r.distance_km===null?'—':`${r.distance_km} км`],
];
const fields = {
 vehicles:[['vin','VIN'],['registration_number','Державний номер'],['make','Марка'],['model','Модель'],['manufacture_year','Рік випуску','number'],['required_license_category','Категорія посвідчення'],['odometer_km','Початковий одометр, км','number'],['activated_at','Дата початку обліку','datetime-local'],['technical_condition','Технічний стан','select',['SERVICEABLE','NEEDS_REPAIR']]],
 drivers:[['full_name','ПІБ'],['phone','Телефон','text',null,false],['license_number','Номер посвідчення','text',null,false],['license_categories','Категорії через кому','csv',null,false],['license_issued_on','Дата видачі посвідчення','date',null,false],['license_valid_until','Посвідчення чинне до','date',null,false],['experience_started_on','Початок водійського стажу','date'],['is_active','Активний працівник','select',[['true','Так'],['false','Ні']]]],
 trips:[['vehicle','Автомобіль','vehicle'],['driver','Водій','driver'],['route_origin','Пункт відправлення'],['route_destination','Пункт призначення'],['planned_start_at','Плановий виїзд','datetime-local'],['planned_end_at','Планове повернення','datetime-local'],['route_description','Опис маршруту','textarea',null,false]],
 'maintenance-plans':[['vehicle','Автомобіль','vehicle'],['title','Назва робіт'],['due_date','Виконати до','date',null,false],['due_odometer_km','Поріг одометра, км','number',null,false],['repeat_days','Повторення через днів','number',null,false],['repeat_km','Повторення через км','number',null,false]],
 'insurance-policies':[['vehicle','Автомобіль','vehicle'],['policy_number','Номер полісу'],['insurer','Страховик'],['valid_from','Початок чинності','date'],['valid_until','Чинний до','date'],['amount','Вартість полісу, грн','decimal',null,false]],
 'technical-inspections':[['vehicle','Автомобіль','vehicle'],['inspected_on','Дата перевірки','date'],['valid_until','Чинна до','date'],['result','Результат','select',['PASSED','FAILED']],['notes','Примітки','textarea',null,false]],
 'medical-exams':[['driver','Водій','driver'],['examined_on','Дата огляду','date'],['valid_until','Чинний до','date'],['result','Результат','select',['FIT','UNFIT']],['notes','Примітки','textarea',null,false]],
 expenses:[['vehicle','Автомобіль','vehicle'],['category','Категорія','select',['FUEL','REPAIR','INSURANCE']],['amount','Сума, грн','decimal'],['incurred_on','Дата витрати','date'],['fuel_liters','Пальне, літрів','decimal',null,false],['description','Опис','textarea',null,false]],
};
const resourceTitles={vehicles:'Автомобілі',drivers:'Водії',trips:'Рейси','maintenance-plans':'Технічне обслуговування','insurance-policies':'Страхові поліси','technical-inspections':'Технічні перевірки','medical-exams':'Медогляди',expenses:'Витрати'};

function localInput(value) {
  const fmt=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Kyiv',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
  return fmt.format(new Date(value)).replace(' ','T');
}
async function editForm(resource, instance=null, custom=null, customTitle=null, submit=null) {
  let schema=(custom||fields[resource]).filter(f=>!instance || !(['odometer_km','activated_at'].includes(f[0])&&resource==='vehicles') && !(f[0]==='vehicle'&&resource==='maintenance-plans'));
  const lookups={};
  for (const type of ['vehicle','driver']) {
    if(schema.some(f=>f[2]===type))lookups[type]=(await all(type==='vehicle'?'vehicles/':'drivers/')).filter(r=>type==='vehicle'?!r.archived_at:r.is_active);
  }
  const html = schema.map(([key,label,type='text',choices=null,required=true])=>{
    let value=instance?.[key] ?? ({activated_at:new Date().toISOString(),incurred_on:new Date().toLocaleDateString('sv-SE',{timeZone:'Europe/Kyiv'}),required_license_category:'B',technical_condition:'SERVICEABLE',is_active:true,odometer_km:0}[key] ?? '');
    if(type==='datetime-local'&&value)value=localInput(value);
    if(type==='csv'&&Array.isArray(value))value=value.join(', ');
    let input;
    if(['vehicle','driver'].includes(type))choices=lookups[type].map(r=>[r.id,type==='vehicle'?r.display_name:r.full_name]);
    if(choices)input=`<select name="${key}" ${required?'required':''}>${!required?'<option value="">—</option>':''}${choices.map(choice=>{const [id,title]=Array.isArray(choice)?choice:[choice,labels[choice]||choice];return `<option value="${e(id)}" ${String(value)===String(id)?'selected':''}>${e(title)}</option>`;}).join('')}</select>`;
    else if(type==='textarea')input=`<textarea name="${key}" ${required?'required':''}>${e(value)}</textarea>`;
    else input=`<input name="${key}" type="${['number','decimal'].includes(type)?'number':type==='csv'?'text':type}" value="${e(value)}" ${required?'required':''} ${['number','decimal'].includes(type)?`min="${type==='decimal'?'0.01':'0'}" step="${type==='decimal'?'0.01':'1'}"`:''}>`;
    return `<label class="${type==='textarea'?'full':''}">${e(label)}${required?'':' <span class="muted">(необов’язково)</span>'}${input}</label>`;
  }).join('');
  showModal(customTitle||`${instance?'Редагувати':'Додати'} · ${resourceTitles[resource]}`,`<form id="entry-form"><div class="form-grid">${html}</div><div id="form-errors" role="alert"></div><div class="form-actions">${button('close','Скасувати')}<button class="primary" type="submit">Зберегти</button></div></form>`);
  document.querySelector('#entry-form').onsubmit=async ev=>{
    ev.preventDefault();const form=ev.target,save=form.querySelector('[type=submit]');save.disabled=true;
    try {
      const values=Object.fromEntries(new FormData(form));
      for(const [key,,type='text',,required=true] of schema) {
        if(values[key]===''&&!required){if(instance)values[key]=['date','number','decimal'].includes(type)||key==='license_number'?null:(type==='csv'?[]:'');else delete values[key];continue;}
        if(type==='datetime-local')values[key]=values[key]+':00'+kyivOffset(values[key]);
        if(['number','vehicle','driver'].includes(type))values[key]=Number(values[key]);
        if(type==='csv')values[key]=values[key].split(',').map(s=>s.trim().toUpperCase()).filter(Boolean);
        if(key==='is_active')values[key]=values[key]==='true';
      }
      const result=submit?await submit(values):await api(resource+'/'+(instance?instance.id+'/':''),{method:instance?'PATCH':'POST',body:JSON.stringify(values)});
      modal.close();await render();toast(['Зміни збережено.',...(result?.warnings||[])].join('\n'));
    } catch(err) {document.querySelector('#form-errors').innerHTML=`<div class="notice error">${e(err.message)}</div>`;}
    finally{save.disabled=false;}
  };
}
function kyivOffset(local) {
  // Resolve the Kyiv UTC offset for the selected calendar date.
  const probe=new Date(local+'Z');
  const zone=new Intl.DateTimeFormat('en-US',{timeZone:'Europe/Kyiv',timeZoneName:'longOffset'}).formatToParts(probe).find(p=>p.type==='timeZoneName').value;
  return zone==='GMT'?'+00:00':zone.replace('GMT','');
}

async function listPage(resource, path=null, search='') {
  const data=await api(path||resource+'/?search='+encodeURIComponent(search));
  if(state.page!==(resource==='maintenance-plans'?'maintenance':resource))return;
  state.rows=data.results;state.next=data.next;state.previous=data.previous;
  let columns,actions;
  if(resource==='vehicles') {
    columns=[['Автомобіль',r=>`<strong>${e(r.make)} ${e(r.model)}</strong><div class="small muted">${e(r.registration_number)}</div>`],['VIN',r=>e(r.vin)],['Рік',r=>e(r.manufacture_year)],['Одометр',r=>`${r.odometer_km.toLocaleString('uk-UA')} км`],['Техстан',r=>r.archived_at?badge('Архівний'):badge(r.technical_condition)]];
    actions=r=>button('vehicle-detail','Картка',r.id)+(!r.archived_at?button('edit','Редагувати',r.id):'');
  } else if(resource==='drivers') {
    columns=[['Водій',r=>`<strong>${e(r.full_name)}</strong><div class="small muted">${e(r.phone)}</div>`],['Посвідчення',r=>e(r.license_number||'Не додано')],['Категорії',r=>e(r.license_categories.join(', '))],['Чинне до',r=>date(r.license_valid_until)],['Стан',r=>badge(r.is_active?'Активний':'Неактивний')]];
    actions=r=>button('driver-detail','Картка',r.id)+button('edit','Редагувати',r.id);
  } else if(resource==='trips') {
    columns=tripColumns;
    actions=r=>button('trip-detail','Картка',r.id)+(r.status==='PLANNED'?button('preflight','Перевірити',r.id)+button('start-trip','Виїзд',r.id)+button('edit','Змінити',r.id)+button('cancel-trip','×',r.id):r.status==='IN_PROGRESS'?button('complete-trip','Повернення',r.id):'');
  } else if(resource==='maintenance-plans') {
    columns=[['Роботи',r=>`<strong>${e(r.title)}</strong>`],['Автомобіль',r=>e(r.vehicle_name)],['Виконати до',r=>date(r.due_date)],['Одометр',r=>r.due_odometer_km===null?'—':`${r.due_odometer_km} км`],['Стан',r=>badge(r.status).replace('У рейсі','Виконується')]];
    actions=r=>button('maintenance-detail','Картка',r.id)+(r.status==='PLANNED'?button('start-maintenance','Почати',r.id)+button('edit','Змінити',r.id)+button('cancel-maintenance','×',r.id):r.status==='IN_PROGRESS'?button('complete-maintenance','Завершити',r.id):'');
  } else if(resource==='expenses') {
    columns=[['Дата',r=>date(r.incurred_on)],['Автомобіль',r=>e(r.vehicle_name)],['Категорія',r=>e(labels[r.category])],['Опис',r=>e(r.description||'—')],['Сума',r=>`<strong>${money(r.amount)}</strong>`]];
  } else if(resource==='my/trips') {
    columns=tripColumns.filter(c=>c[0]!=='Водій');
  }
  const driverView=resource==='my/trips';
  content.innerHTML=pageHeading(driverView?'Мої рейси':resourceTitles[resource],driverView?'Призначення та історія ваших поїздок.':'Актуальні записи та історія автопарку.',driverView?'':button('create','＋ Додати запис','','primary'))+
    `<div class="toolbar">${['vehicles','drivers','trips'].includes(resource)?`<label class="search">Пошук<input id="search" value="${e(search)}" placeholder="Знайти запис…"></label>${button('search','Знайти')}`:''}<span class="small muted">Записів: ${data.count}</span></div><section class="panel">${table(data.results,columns,actions)}<div class="pagination"><span>${data.results.length} із ${data.count}</span><div>${state.previous?button('previous','← Назад'):''} ${state.next?button('next','Далі →'):''}</div></div></section>`;
}
async function overview() {
  const data=await api('dashboard/');if(state.page!=='overview')return;
  content.innerHTML=pageHeading('Робота автопарку','Усе важливе для вашого робочого дня.',button('new-trip','＋ Запланувати рейс','','primary'))+
    `<div class="cards">${[['Автомобілі',data.vehicles,'В активному обліку'],['Водії',data.drivers,'Активні працівники'],['Рейси в дорозі',data.active_trips,`${data.planned_trips} заплановано`],['Витрати цього місяця',money(data.monthly_expenses),'До сьогодні включно']].map(([label,value,note])=>`<article class="card"><div class="card-label">${label}<span>↗</span></div><div class="card-value ${label.startsWith('Витрати')?'small-value':''}">${value}</div><div class="card-note">${note}</div></article>`).join('')}</div>`+
    `<div class="summary-banner"><div><h2>${data.active_reminders?'Потребують вашої уваги':'Автопарк під контролем'}</h2><p>${data.active_reminders} активних нагадувань · ${data.unread} непрочитаних повідомлень</p></div><a href="#notifications">Переглянути повідомлення →</a></div>`+
    `<div class="two-columns"><section class="panel"><div class="panel-title"><h2>Останні рейси</h2><a href="#trips">Усі рейси →</a></div>${table(data.latest_trips,tripColumns.filter(c=>!['Водій','Пробіг'].includes(c[0])))}</section><section class="panel"><div class="panel-title"><h2>Сьогодні у фокусі</h2></div><div class="panel-body"><div class="mini-stat">У дорозі<strong>${data.active_trips}</strong></div><div class="mini-stat">Заплановані рейси<strong>${data.planned_trips}</strong></div><div class="mini-stat">Нагадування<strong>${data.active_reminders}</strong></div><p class="small muted" style="margin-top:20px">Перед виїздом перевірте посвідчення водія, технічний стан і попередження щодо документів.</p><a href="#reports">Відкрити аналітику →</a></div></section></div>`;
}
async function documents() {
  const resource=state.documentTab,data=await api(resource+'/');state.rows=data.results;
  const isPolicy=resource==='insurance-policies',isMedical=resource==='medical-exams';
  const vehicles=await all('vehicles/'),drivers=await all('drivers/');
  if(state.page!=='documents')return;
  const name=id=>(isMedical?drivers:vehicles).find(x=>x.id===id);
  const columns=[['Автомобіль / водій',r=>{const obj=name(isMedical?r.driver:r.vehicle);return e(isMedical?obj?.full_name:obj?.display_name);}],
    [isPolicy?'Поліс':'Результат',r=>isPolicy?`<strong>${e(r.policy_number)}</strong><div class="small muted">${e(r.insurer)}</div>`:badge(r.result)],
    ['Дата',r=>date(r.valid_from||r.inspected_on||r.examined_on)],['Чинність до',r=>date(r.valid_until)],['Примітки',r=>e(r.notes||'—')]];
  content.innerHTML=pageHeading('Документи та перевірки','Історія страхування, технічних перевірок і медоглядів.',button('create-document','＋ Додати запис','','primary'))+
    `<div class="tabs">${['insurance-policies','technical-inspections','medical-exams'].map(r=>button('document-tab',resourceTitles[r],r,r===resource?'active':'')).join('')}</div><section class="panel">${table(data.results,columns)}</section><p class="small muted">Показано останні ${data.results.length} із ${data.count} записів. Історичні документи зберігаються; поновлення додається новим записом.</p>`;
}
async function notifications() {
  const rows=await all('notifications/');if(state.page!=='notifications')return;
  content.innerHTML=pageHeading('Центр повідомлень','Нагадування про строки та стан документів.')+
    `<section class="panel">${rows.length?rows.map(r=>`<article class="notification ${r.read_at?'read':''}"><div>${badge(r.severity_snapshot)}<p>${e(r.message)}</p><span class="small muted">${date(r.created_at)} · перевірено ${date(r.last_checked_at)} · ${r.is_active?'Проблема активна':'Вже не активне'}</span></div>${r.read_at?'<span class="small muted">Прочитано</span>':button('read','Прочитано',r.id)}</article>`).join(''):empty('У вас поки немає повідомлень.')}</section><p class="small muted">«Прочитано» показує стан повідомлення. Активність нагадування оновлюється після перевірки строків і документів.</p>`;
}
async function profile() {
  if(state.page!=='profile')return;
  const d=state.me.driver;
  content.innerHTML=pageHeading('Мій профіль','Ваші облікові дані та документи.')+`<section class="panel"><div class="panel-body"><div class="profile-name">${e(d.full_name)}</div><dl class="profile-grid">${[['Телефон',d.phone],['Посвідчення',d.license_number],['Категорії',d.license_categories.join(', ')],['Чинне до',date(d.license_valid_until)],['Початок стажу',date(d.experience_started_on)],['Обліковий запис',state.me.username]].map(([label,val])=>`<div><dt>${label}</dt><dd>${e(val||'Не додано')}</dd></div>`).join('')}</dl></div></section><section class="panel"><div class="panel-title"><h2>Медогляди</h2></div>${table(d.medical_exams,[['Дата',r=>date(r.examined_on)],['Чинність до',r=>date(r.valid_until)],['Результат',r=>badge(r.result)]])}</section><p class="muted small">Для зміни документів зверніться до керівника автопарку.</p>`;
}
const columnNames={vehicle_id:'Авто №',vehicle:'Автомобіль',driver:'Водій',trip_id:'Рейс №',category:'Категорія',amount:'Сума, грн',currency:'Валюта',busy_hours:'Фактичні години',calendar_hours:'Календарні години',utilization_percent:'Завантаженість, %',planned_hours:'Планові години',distance_km:'Пробіг, км',duration_hours:'Тривалість, год'};
async function auditEntries(path='audit-entries/') {
  const data=await api(path);if(state.page!=='audit')return;
  state.next=data.next;state.previous=data.previous;
  const columns=[['Час',r=>date(r.occurred_at)],['Операція',r=>e(operationLabels[r.event_name]||r.event_name)],
    ['Запис',r=>e((r.entity_type==='trips.trip'?'Рейс':'ТО')+' №'+r.entity_id)],
    ['Виконавець',r=>e(r.actor_name||'Системна операція')],
    ['Результат',r=>badge(r.details.to_status||r.details.status||'')]];
  content.innerHTML=pageHeading('Історія операцій','Планування та зміни станів рейсів і технічного обслуговування.')+
    `<section class="panel">${table(data.results,columns)}<div class="pagination"><span>${data.results.length} із ${data.count}</span><div>${state.previous?button('previous','← Назад'):''} ${state.next?button('next','Далі →'):''}</div></div></section>`;
}
async function reports() {
  const vehicles=await all('vehicles/'),drivers=await all('drivers/');
  if(state.page!=='reports')return;
  const today=new Date().toLocaleDateString('sv-SE',{timeZone:'Europe/Kyiv'});
  content.innerHTML=pageHeading('Звіти й аналітика','Завантаженість, витрати та використання транспорту.')+
    `<form id="report-form" class="toolbar"><label>Звіт<select name="type"><option value="utilization">Завантаженість</option><option value="expenses">Витрати</option><option value="usage">Використання</option></select></label><label>Від<input type="date" name="from" value="${today.slice(0,8)}01" required></label><label>До<input type="date" name="to" value="${today}" required></label><label>Автомобіль<select name="vehicle_id"><option value="">Усі автомобілі</option>${vehicles.map(v=>`<option value="${v.id}">${e(v.display_name)}</option>`).join('')}</select></label><label id="driver-filter" hidden>Водій<select name="driver_id"><option value="">Усі водії</option>${drivers.map(d=>`<option value="${d.id}">${e(d.full_name)}</option>`).join('')}</select></label><button type="submit" class="primary">Побудувати звіт</button></form><div id="report-result"></div>`;
  const form=document.querySelector('#report-form');
  form.elements.type.onchange=()=>document.querySelector('#driver-filter').hidden=form.elements.type.value!=='usage';
  form.onsubmit=async ev=>{
    ev.preventDefault();const node=document.querySelector('#report-result');node.innerHTML='<p class="muted">Обчислення…</p>';
    try {
      const values=new FormData(form),kind=values.get('type');values.delete('type');if(kind!=='usage')values.delete('driver_id');
      const data=await api(`reports/${kind}/?`+new URLSearchParams(values));
      const totals=Object.entries(data.totals).filter(([,v])=>v===null||typeof v!=='object').filter(([k])=>k!=='currency');
      const names={busy_hours:'Фактичні години',calendar_hours:'Календарні години',utilization_percent:'Завантаженість, %',amount:'Витрати, грн',completed_trip_count:'Завершених рейсів',total_distance_km:'Пробіг, км',total_completed_duration_hours:'Тривалість, год',average_distance_km:'Середній пробіг, км'};
      node.innerHTML=`<section class="panel"><div class="panel-body"><div class="report-totals">${totals.map(([k,v])=>`<div><small>${e(names[k]||k)}</small><strong>${v===null?'—':e(v)}</strong></div>`).join('')}</div><p class="definition">${e(data.definition)}</p><p class="small muted" style="margin:12px 0 0">Станом на ${date(data.as_of)}</p></div>${table(data.rows,data.columns.map(key=>[columnNames[key]||key,r=>r[key]===null?'—':e(labels[r[key]]||r[key])]))}</section>`+
        (data.totals.by_month?`<section class="panel"><div class="panel-title"><h2>Витрати за місяцями</h2></div>${table(Object.entries(data.totals.by_month).map(([month,amount])=>({month,amount})),[['Місяць',r=>e(r.month)],['Сума',r=>money(r.amount)]])}</section>`:'')+
        (data.totals.other_status_counts?`<p class="muted small">Інші стани за плановим виїздом: ${Object.entries(data.totals.other_status_counts).map(([k,v])=>`${e(labels[k])}: ${v}`).join(' · ')||'немає'}</p>`:'');
      for(const group of ['vehicle','driver'])if(data['by_'+group])node.innerHTML+=`<section class="panel"><div class="panel-title"><h2>${group==='vehicle'?'За автомобілями':'За водіями'}</h2></div>${table(data['by_'+group],[['Назва',r=>e(r.name)],['Рейсів',r=>e(r.trip_count)],['Пробіг, км',r=>e(r.distance_km)],['Тривалість, год',r=>e(r.duration_hours)]])}</section>`;
    }catch(err){node.innerHTML=`<div class="notice error">${e(err.message)}</div>`;}
  };
  form.requestSubmit();
}

async function detail(kind,id) {
  const r=await api(`${kind}/${id}/`),isVehicle=kind==='vehicles';
  const trips=await all(`trips/?${isVehicle?'vehicle':'driver'}_id=${id}`);
  let html=`<div class="profile-grid">${Object.entries(isVehicle?{VIN:r.vin,'Державний номер':r.registration_number,'Одометр':r.odometer_km+' км','Технічний стан':labels[r.technical_condition]}:{'Посвідчення':r.license_number||'Відсутнє','Категорії':r.license_categories.join(', '),'Чинне до':date(r.license_valid_until),'Телефон':r.phone}).map(([k,v])=>`<div><span class="small muted">${e(k)}</span><p>${e(v)}</p></div>`).join('')}</div><h3>Історія рейсів</h3>${table(trips,tripColumns.filter(c=>c[0]!== (isVehicle?'Автомобіль':'Водій')))}`;
  if(isVehicle){
    const expenses=await all(`expenses/?vehicle_id=${id}`),maintenance=await all(`maintenance-plans/?vehicle_id=${id}`),policies=await all(`insurance-policies/?vehicle_id=${id}`),inspections=await all(`technical-inspections/?vehicle_id=${id}`);
    html+=`<h3 style="margin-top:25px">Техобслуговування</h3>${table(maintenance,[['Роботи',r=>e(r.title)],['Дата',r=>date(r.due_date)],['Стан',r=>badge(r.status)]])}<h3 style="margin-top:25px">Витрати</h3>${table(expenses,[['Дата',r=>date(r.incurred_on)],['Категорія',r=>e(labels[r.category])],['Сума',r=>money(r.amount)]])}<h3 style="margin-top:25px">Поліси</h3>${table(policies,[['Номер',r=>e(r.policy_number)],['Чинний до',r=>date(r.valid_until)]])}<h3 style="margin-top:25px">Технічні перевірки</h3>${table(inspections,[['Дата',r=>date(r.inspected_on)],['Результат',r=>badge(r.result)],['Чинна до',r=>date(r.valid_until)]])}`;
    if(!r.archived_at)html+=`<div class="form-actions">${button('archive','Архівувати автомобіль',id,'danger')}</div>`;
  }else{
    const exams=await all(`medical-exams/?driver_id=${id}`);
    html+=`<h3 style="margin-top:25px">Медогляди</h3>${table(exams,[['Дата',r=>date(r.examined_on)],['Чинний до',r=>date(r.valid_until)],['Результат',r=>badge(r.result)]])}`;
    if(state.me.is_admin)html+=`<div class="form-actions">${button('link-account','Прив’язати обліковий запис',id)}</div>`;
  }
  showModal(isVehicle?r.display_name:r.full_name,html);
}


async function tripDetail(id) {
  const r=await api(`trips/${id}/`);
  const entries=[['Автомобіль',r.vehicle_name],['Водій',r.driver_name],['Маршрут',r.route_origin+' → '+r.route_destination],
    ['Плановий виїзд',date(r.planned_start_at)],['Планове повернення',date(r.planned_end_at)],['Фактичний виїзд',date(r.actual_start_at)],
    ['Фактичне повернення',date(r.actual_end_at)],['Початковий одометр',r.start_odometer_km],['Кінцевий одометр',r.end_odometer_km],
    ['Пробіг, км',r.distance_km],['Опис',r.route_description||'—'],['Причина скасування',r.cancellation_reason||'—']];
  showModal('Картка рейсу',badge(r.status)+`<dl class="profile-grid" style="margin-top:20px">${entries.map(([k,v])=>`<div><dt>${e(k)}</dt><dd>${e(v??'—')}</dd></div>`).join('')}</dl>`);
}
async function maintenanceDetail(id) {
  const plan=await api(`maintenance-plans/${id}/`),records=await all(`maintenance-records/?plan_id=${id}`);
  showModal('Картка техобслуговування',`<h3>${e(plan.title)}</h3>${badge(plan.status).replace('У рейсі','Виконується')}<p class="muted" style="margin-top:16px">${e(plan.vehicle_name)}</p>`+
    table(records,[['Виконано',r=>date(r.performed_at)],['Одометр',r=>e(r.odometer_km)+' км'],['Роботи',r=>e(r.work_description)],['Результат',r=>badge(r.result_condition)]])+
    `<p class="small muted" style="margin-top:18px">Поріг: ${date(plan.due_date)} / ${plan.due_odometer_km??'—'} км. Повторення: ${plan.repeat_days??'—'} днів / ${plan.repeat_km??'—'} км.</p>`);
}

document.addEventListener('click',async event=>{
  const target=event.target.closest('[data-action]');if(!target)return;
  const action=target.dataset.action,id=target.dataset.id,resource=state.page==='maintenance'?'maintenance-plans':state.page;
  target.disabled=true;
  try {
    if(action==='close')modal.close();
    if(action==='create')await editForm(resource);
    if(action==='new-trip')await editForm('trips');
    if(action==='edit')await editForm(resource,state.rows.find(r=>r.id===Number(id)));
    if(action==='create-document')await editForm(state.documentTab);
    if(action==='document-tab'){state.documentTab=id;await documents();}
    if(action==='search')await listPage(resource,null,document.querySelector('#search').value);
    if(action==='next'||action==='previous') {
      if(state.page==='audit')await auditEntries(state[action]);
      else await listPage(resource,state[action]);
    }
    if(action==='vehicle-detail')await detail('vehicles',id);
    if(action==='driver-detail')await detail('drivers',id);
    if(action==='trip-detail')await tripDetail(id);
    if(action==='maintenance-detail')await maintenanceDetail(id);
    if(action==='preflight'){
      const data=await api(`trips/${id}/preflight/`);
      showModal('Перевірка перед виїздом',data.blockers.map(s=>`<div class="notice error">${e(s)}</div>`).join('')+data.warnings.map(s=>`<div class="notice warning">${e(s)}</div>`).join('')+(!data.blockers.length?'<div class="notice">Виїзд дозволений. Попередження потребують уваги керівника.</div>':''));
    }
    if(action==='start-trip'||action==='start-maintenance'||action==='cancel-maintenance'){
      const path=action==='start-trip'?`trips/${id}/start/`:`maintenance-plans/${id}/${action==='start-maintenance'?'start':'cancel'}/`;
      const result=await api(path,{method:'POST',body:'{}'});await render();toast(['Операцію виконано.',...(result.warnings||[])].join('\n'));
    }
    if(action==='complete-trip')await editForm('',null,[['end_odometer_km','Кінцевий одометр, км','number']],'Повернення з рейсу',data=>api(`trips/${id}/complete/`,{method:'POST',body:JSON.stringify(data)}));
    if(action==='cancel-trip')await editForm('',null,[['cancellation_reason','Причина скасування','textarea']],'Скасування рейсу',data=>api(`trips/${id}/cancel/`,{method:'POST',body:JSON.stringify(data)}));
    if(action==='complete-maintenance')await editForm('',null,[['work_description','Виконані роботи','textarea'],['result_condition','Стан після ТО','select',['SERVICEABLE','NEEDS_REPAIR']],['amount','Вартість, грн','decimal',null,false]],'Завершення техобслуговування',data=>api(`maintenance-plans/${id}/complete/`,{method:'POST',body:JSON.stringify(data)}));
    if(action==='link-account')await editForm('',null,[['user_id','Номер облікового запису з адміністрування','number']],'Прив’язка кабінету водія',data=>api(`drivers/${id}/link-account/`,{method:'POST',body:JSON.stringify(data)}));
    if(action==='read'){await api(`notifications/${id}/read/`,{method:'POST',body:'{}'});await notifications();}
    if(action==='archive'&&confirm('Архівувати автомобіль? Історію буде збережено.')){await api(`vehicles/${id}/archive/`,{method:'POST',body:'{}'});modal.close();await render();toast('Автомобіль архівовано.');}
  }catch(err){toast(err.message);}finally{target.disabled=false;}
});

const navManager=[['overview','◫','Огляд'],['vehicles','▱','Автомобілі'],['drivers','♧','Водії'],['trips','⇄','Рейси'],['maintenance','⚙','Техобслуговування'],['documents','▤','Документи'],['expenses','₴','Витрати'],['notifications','◷','Повідомлення'],['reports','▥','Звіти'],['audit','≡','Історія операцій']];
const navDriver=[['profile','○','Мій профіль'],['my/trips','⇄','Мої рейси'],['notifications','◷','Повідомлення']];
async function render() {
  state.page=location.hash.slice(1)||(state.me.role==='DRIVER'?'profile':'overview');
  const nav=state.me.role==='DRIVER'?navDriver:navManager;
  const selected=nav.find(n=>n[0]===state.page);
  if(!selected){location.hash=nav[0][0];return;}
  document.querySelector('#navigation').innerHTML=nav.map(([route,icon,title])=>`<a href="#${route}" class="${route===state.page?'active':''}"><span class="nav-icon">${icon}</span>${title}</a>`).join('')+(state.me.is_admin?'<a href="/admin/" target="_blank" rel="noopener"><span class="nav-icon">↗</span>Адміністрування</a>':'');
  document.querySelector('#breadcrumb').textContent=selected[2];
  document.title=selected[2]+' · Автопарк';
  content.innerHTML='<p class="muted">Завантаження…</p>';
  try {
    if(state.page==='overview')await overview();
    else if(state.page==='documents')await documents();
    else if(state.page==='notifications')await notifications();
    else if(state.page==='reports')await reports();
    else if(state.page==='audit')await auditEntries();
    else if(state.page==='profile'){state.me=await api('me/');await profile();}
    else await listPage(state.page==='maintenance'?'maintenance-plans':state.page);
  }catch(err){content.innerHTML=`<div class="notice error">${e(err.message)}</div>`;}
}
window.addEventListener('hashchange',render);
(async()=>{
  try {state.me=await api('me/');document.querySelector('#user-label').textContent=`${state.me.username} · ${state.me.role==='DRIVER'?'Водій':'Керівник'}`;await render();}
  catch(err){content.innerHTML=`<div class="notice error">${e(err.message)} <a href="/login/">Увійти повторно</a></div>`;}
})();

setInterval(()=>{if(state.me && state.page==='notifications' && document.visibilityState==='visible' && !modal.open) notifications().catch(()=>{});},30000);
