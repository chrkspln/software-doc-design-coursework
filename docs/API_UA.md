# Контракт REST API

Базовий шлях `/api/v1/`. Вхід — `/login/`, вихід — POST `/logout/`. Один origin, session cookie та CSRF. JSON-запити POST/PATCH надсилають заголовок `X-CSRFToken`. Анонімний заборонений API-запит повертає 403. Списки пагіновані: `count`, `next`, `previous`, `results`; сторінка до 50 записів.

| Ресурс | Доступні операції |
|---|---|
| `vehicles/` | GET/POST; GET/PATCH `{id}/`; POST `{id}/archive/` |
| `drivers/` | GET/POST; GET/PATCH `{id}/`; POST `{id}/link-account/` лише адміністратору |
| `medical-exams/` | GET/POST; GET `{id}/` |
| `trips/` | GET/POST; GET/PATCH `{id}/`; GET `{id}/preflight/`; POST `{id}/start/`, `complete/`, `cancel/` |
| `maintenance-plans/` | GET/POST; GET/PATCH `{id}/`; POST `{id}/start/`, `complete/`, `cancel/` |
| `maintenance-records/` | GET; GET `{id}/` |
| `insurance-policies/` | GET/POST; GET `{id}/`; необов’язковий `amount` при створенні додає одну витрату |
| `technical-inspections/` | GET/POST; GET `{id}/` |
| `expenses/` | GET/POST; GET `{id}/` |
| `reminders/` | GET активних ситуацій; GET активного `{id}/` |
| `notifications/` | GET власних; GET власного `{id}/`; POST `{id}/read/` |
| `audit-entries/` | GET списку та `{id}/` для керівника/адміністратора |
| `my/trips/` | GET власних рейсів водія; GET власного `{id}/` |
| `me/` | GET власної ролі та профілю |
| `dashboard/` | GET огляду керівника |
| `reports/utilization/`, `reports/expenses/`, `reports/usage/` | GET із `from`, `to`, необов’язковим `vehicle_id`; `driver_id` лише для usage |

Усі доменні ресурси, крім власних me/my-trips/notifications, призначені керівнику/адміністратору. Історичні записи зберігаються; зміни виконуються через PATCH або спеціальну дію з таблиці.

Фільтри: рейси — `vehicle_id`, `driver_id`, `status`; документи/витрати/ТО — відповідний `vehicle_id`; медогляди — `driver_id`; історія ТО — `plan_id`; витрати — `category`; автомобілі, водії та рейси — `search`. `page` перемикає сторінку. `my/trips/` підтримує фільтр стану; водій визначається за поточною сесією.

Дата має формат `YYYY-MM-DD`; DateTime — ISO 8601 з часовим зміщенням. Гроші передаються десятковим рядком; одометр — ціле число кілометрів. Поля `id`, `created_by`, `created_at`, `updated_at`, `status` і фактичні показники одометра захищені від загального PATCH. Під час створення й редагування моделей невідомі та захищені вхідні поля відхиляються.

## Основні тіла запитів

### Історія операцій

`GET /api/v1/audit-entries/` повертає пагінований список операцій із рейсами й ТО, від найновішої. Фільтри: `entity_type` (`trips.trip` або `maintenance.maintenanceplan`), `entity_id`, `event_name`. Приклад: `?entity_type=trips.trip&entity_id=1&event_name=trip.completed`.

Запис містить `event_id`, `event_name`, `entity_type`, `entity_id`, `actor_name`, `occurred_at` і `details`. Виконавець визначається сервером за сесією; `null` означає сервісний виклик без переданого користувача. У `details` зберігаються стан або перехід станів; завершення рейсу також містить кінцевий одометр, завершення ТО — номер історичного запису та пробіг. GET доступний керівнику й адміністратору; операції запису через цей ресурс повертають 405.

### Рейси й ТО

Планування рейсу:

```json
{
  "vehicle": 1,
  "driver": 1,
  "route_origin": "Львів",
  "route_destination": "Стрий",
  "planned_start_at": "2026-11-23T09:00:00+02:00",
  "planned_end_at": "2026-11-23T13:00:00+02:00"
}
```

Наведені дата й ID є прикладом формату; під час запуску виберіть реальні записи й вільний період. Створення повертає рейс і `warnings` із зауваженнями до документів. Перевірка посвідчення перед виїздом виконується під час старту.

Старт — `{}` для поточного часу або `{"actual_start_at": "..."}` для фактичного минулого моменту. `preflight` повертає `blockers` і `warnings`; start повторює всі перевірки в транзакції.

Завершення — `{"end_odometer_km": 10120}`; необов’язково `actual_end_at`. Час повернення має бути пізнішим за виїзд і в межах поточного моменту; кінцевий одометр — щонайменше початковим. Скасування — `{"cancellation_reason": "Зміна плану"}`.

Завершення ТО:

```json
{
  "work_description": "Заміна мастила й фільтрів",
  "result_condition": "SERVICEABLE",
  "amount": "2000.00"
}
```

`amount` необов’язковий. Значення `result_condition` — SERVICEABLE або NEEDS_REPAIR. Завершення переводить поточне ТО зі стану IN_PROGRESS у COMPLETED.

Помилки мають структуру `{"code": "...", "message": "...", "fields": {...}}`. Успішні запити повертають 200/201; некоректний ввід — 400; заборонена операція — 403; відсутній/чужий ресурс — 404; конфлікт стану або обмеження БД — 409.
