# Команды

Как поставить зависимости, собрать, проверить и запустить проект. Отметка «✓ работает» — команда запускалась на этой машине и прошла;
«✗» — упала, ниже конец вывода и причина. Пересборка: `devscan.py discover` (найти), `devscan.py run` (проверить).

## Основные

### Лучшая команда каждого вида
<!-- sa:auto id="summary" -->
| Папка | Что | Команда | Проверка |
|---|---|---|---|
| `.` | подготовка | `cp .env.example .env` | ✓ работает |
| `.` | зависимости | `npm install` | ✓ работает |
| `.` | тесты | `npm test` | ✓ работает |
| `.` | запуск | `npm run dev` | ? не проверена |
| `.` | миграции | `npm i && npx prisma migrate dev && npm run dev` | ✗ упала |
<!-- sa:auto-end -->

## Папка `.`

### `setup-991d7d` подготовка: cp .env.example .env
<!-- sa:auto id="cmd:setup-991d7d" -->
- Команда: `cp .env.example .env`
- Вид: подготовка; откуда: по стеку — .env.example:1
- Проверка: ✓ работает, 2026-11-30 10:00, 3.0 с
- Заметка: значения — у человека или из хранилища секретов; имена: DATABASE_URL, REDIS_URL, STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET, SMTP_HOST, JWT_SECRET, FEATURE_PARTIAL_REFUNDS, WAREHOUSE_API_URL
<!-- sa:auto-end -->

### `install-37662c` зависимости: npm install
<!-- sa:auto id="cmd:install-37662c" -->
- Команда: `npm install`
- Вид: зависимости; откуда: манифест — package.json:1
- Проверка: ✓ работает, 2026-11-30 10:00, 3.0 с
- Заметка: нет lock-файла — версии зависимостей не зафиксированы
<!-- sa:auto-end -->

### `test-240396` тесты: npm test
<!-- sa:auto id="cmd:test-240396" -->
- Команда: `npm test`
- Вид: тесты; откуда: манифест — package.json:5
- Проверка: ✓ работает, 2026-11-30 10:00, 3.0 с
- Заметка: vitest run
<!-- sa:auto-end -->

### `run-066220` запуск: npm run dev
<!-- sa:auto id="cmd:run-066220" -->
- Команда: `npm run dev`
- Вид: запуск; откуда: манифест — package.json:5
- Проверка: ? не проверена
- Заметка: tsx watch src/server.ts
<!-- sa:auto-end -->

### `migrate-7fb80f` миграции: npm i && npx prisma migrate dev && npm run dev
<!-- sa:auto id="cmd:migrate-7fb80f" -->
- Команда: `npm i && npx prisma migrate dev && npm run dev`
- Вид: миграции; откуда: readme — README.md:6
- Проверка: ✗ упала, 2026-11-30 10:01, None с
- Заметка: нужен PostgreSQL на 5432 (DATABASE_URL); тестам не нужен — Prisma в тестах замокан (test/orders.test.ts:3)
- Конец вывода:
```
Error: P1001: Can't reach database server at `localhost:5432`
```
<!-- sa:auto-end -->
