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
| `my/trips/` | GET власних рейсів водія; GET власного `{id}/` |
| `me/` | GET власної ролі та профілю |
| `dashboard/` | GET огляду керівника |
| `reports/utilization/`, `reports/expenses/`, `reports/usage/` | GET із `from`, `to`, необов’язковим `vehicle_id`; `driver_id` лише для usage |

Усі доменні ресурси, крім власних me/my-trips/notifications, призначені керівнику/адміністратору. DELETE і PUT не реалізовано: історичні записи зберігаються, дозволені часткові зміни — PATCH або спеціальна дія.

Фільтри: рейси — `vehicle_id`, `driver_id`, `status`; документи/витрати/ТО — відповідний `vehicle_id`; медогляди — `driver_id`; історія ТО — `plan_id`; витрати — `category`; автомобілі, водії та рейси — `search`. `page` перемикає сторінку. `my/trips/` підтримує стан, але ідентичність водія завжди визначається сесією.

Дата має формат `YYYY-MM-DD`; DateTime — ISO 8601 з часовим зміщенням. Гроші передаються десятковим рядком; одометр — ціле число кілометрів. Поля id, creator, timestamps, status і похідні одометри захищені від загального PATCH. Під час створення й редагування моделей невідомі та захищені вхідні поля відхиляються.

## Основні тіла запитів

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

Наведені дата й ID є прикладом формату; під час запуску виберіть реальні записи й вільний період. Створення повертає рейс і warnings. Проблеми документів при плануванні не блокують його створення.

Старт — `{}` для поточного часу або `{"actual_start_at": "..."}` для фактичного минулого моменту. `preflight` повертає `blockers` і `warnings`; start повторює всі перевірки в транзакції.

Завершення — `{"end_odometer_km": 10120}`; необов’язково `actual_end_at`. Час не може бути майбутнім, одометр не може зменшуватися. Скасування — `{"cancellation_reason": "Зміна плану"}`.

Завершення ТО:

```json
{
  "work_description": "Заміна мастила й фільтрів",
  "result_condition": "SERVICEABLE",
  "amount": "2000.00"
}
```

`amount` необов’язковий. Значення `result_condition` — SERVICEABLE або NEEDS_REPAIR. Повторне завершення відхиляється.

Помилки мають структуру `{"code": "...", "message": "...", "fields": {...}}`. Успішні запити повертають 200/201; некоректний ввід — 400; заборонена операція — 403; відсутній/чужий ресурс — 404; конфлікт стану або обмеження БД — 409.
