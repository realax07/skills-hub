# Грабли

Что не работает и почему, что нужно сделать перед запуском. Пополняется после каждой упавшей команды: `devscan.py note <repo> <id> "почему"`.
Свои находки пиши вне блоков `sa:auto`, строкой: «симптом — причина — что делать».

## Команды

### Что не работает и почему
<!-- sa:auto id="pitfalls:commands" -->
- Перед запуском: `cp .env.example .env` (.) — значения — у человека или из хранилища секретов; имена: DATABASE_URL, REDIS_URL, STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET, SMTP_HOST, JWT_SECRET, FEATURE_PARTIAL_REFUNDS, WAREHOUSE_API_URL
- `npm i && npx prisma migrate dev && npm run dev` (.): ✗ упала — нужен PostgreSQL на 5432 (DATABASE_URL); тестам не нужен — тесты не обращаются к базе (test/orders.test.ts:3)
<!-- sa:auto-end -->
