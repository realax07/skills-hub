# Рецепты

Типовые доработки этого проекта: образец в коде и шаги. Новый вход, поле, подписчик — делай как в образце: тот же слой, те же имена,
та же регистрация и тот же вид теста.

## Типовые доработки

### Добавить тест
<!-- sa:auto id="recipe:test" -->
- Образец: tests/test_tracking.py (unit/integration, тестов в файле 2)
- Запуск: `python3 -m unittest discover -s tests -v`
<!-- sa:auto-end -->
- **Шаги:**
  1. Файл `tests/test_<модуль>.py`: `import unittest`, импорты `from parcels import api, repo` (tests/test_tracking.py:1-3).
  2. Класс `<Тема>Test(unittest.TestCase)`; в `setUp` — `repo.reset()` для чистой in-memory БД (tests/test_tracking.py:6-8).
  3. Тест через публичный вход: `api.handle_<имя>({...})`, проверка `r["ok"]` (tests/test_tracking.py:11).
  4. На тему — два теста: happy path и негативный (`assertFalse(r["ok"])`) (tests/test_tracking.py:10-17).
  5. Проверка: `python3 -m unittest discover -s tests -v`, затем `.venv/bin/ruff check parcels tests`.

### Добавить вход для шлюза
Образец: parcels/api.py:5 (handle_register), регистрация parcels/api.py:15 (HANDLERS)
- **Шаги:**
  1. Логика — функция в `parcels/tracking.py`: валидация входа → `return fail(...)`, успех → `return ok({...})` (parcels/tracking.py:11-15).
  2. Обёртка в `parcels/api.py`: `def handle_<имя>(payload: dict) -> dict:` — `r = tracking.<функция>(payload.get("..."), ...)`; вернуть `{"ok": r.ok, "data": r.value, "error": r.error}` (parcels/api.py:5-7).
  3. Зарегистрировать в словаре `HANDLERS`: `"parcels.<имя>": handle_<имя>` (parcels/api.py:15).
  4. Тест по рецепту «Добавить тест» — happy path + негативный через `api.handle_<имя>`.
  5. Проверка: `python3 -m unittest discover -s tests -v`, `.venv/bin/ruff check parcels tests`.

### Добавить данные (таблица или поле)
Образец: parcels/repo.py:12 (схема), parcels/tracking.py:21 (запрос)
- **Шаги:**
  1. Схему менять только в теле `repo.db()` — добавить `create table if not exists ...` (parcels/repo.py:12-13); механизма миграций в проекте нет.
  2. Чтение/запись — `repo.db().execute(sql, (параметры,))` с плейсхолдерами `?`; строки запроса со значениями не склеивать (parcels/tracking.py:21).
  3. Результат операции — `Result` (`ok`/`fail`), не исключение; «не найдено» — `cur.rowcount == 0 → fail("not found")` (parcels/tracking.py:22-23).
  4. Тест через `api.handle_*` с `repo.reset()` в `setUp` — happy path + негативный.
  5. Проверка: `python3 -m unittest discover -s tests -v`, `.venv/bin/ruff check parcels tests`.
