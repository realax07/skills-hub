# Пример 1: сервис на Python без фреймворка — команды, соглашения, рецепт руками, devcheck

Проект: запись на приём к врачу, стандартная библиотека, SQLite, Makefile, GitHub Actions. Запрос: «подготовь репозиторий для агентов».

## Команды

`devscan.py discover` нашёл 10 команд, `devscan.py run`:

```
  ▶ install-36033c [.] python3 -m venv .venv && .venv/bin/python -m pip install -q -r requirements-dev.txt
    ✓ ok за 2.8 с
  ▶ lint-8dd237 [.] make lint
    ✗ failed за 0.5 с (код 2): make: *** [lint] Error 1
  ▶ lint-ecd479 [.] .venv/bin/python -m ruff check .
    ✓ ok за 0.3 с
  ▶ test-15feb7 [.] python -m unittest discover -s tests -t .
    ✗ missing за 0.0 с (код 127): /bin/sh: python: command not found
  ▶ other-ad815e [.] make test
    ✓ ok за 0.1 с
```

Лучшая команда тестов по источнику — из CI, но на этой машине нет `python`; скрипт сам попробовал `make test`. Причины записаны:

```
devscan.py note . lint-8dd237 "make lint вызывает ruff из PATH, а ruff стоит в .venv — работает .venv/bin/python -m ruff check ."
devscan.py note . test-15feb7 "в CI python — это 3.11 из setup-python; на macOS python нет, работает make test (.venv)"
```

## Соглашения

**Плохо:**

```
### Ошибки
- свои классы ошибок: 3 мест в 1 файлах — app/errors.py:1, app/errors.py:5, app/errors.py:9
- **Правило:** ошибки обрабатываются через исключения
```

Учебник, а не проект: агент поймает `Exception` и вернёт 500, потому что не знает, где ошибка превращается в HTTP-код.

**Хорошо:**

```
- **Правило:** ошибка предметной области — подкласс BookingError со status (app/errors.py:1), бросается из сервиса, в HTTP-код превращает app/server.py:23
```

То же для остальных разделов — по одной строке с образцом: «вход — функция в app/handlers/<сущность>.py, регистрация в ROUTES app/server.py:9»,
«настройки — только app/config.py из BOOKING_*», «доступа нет — не принято, app/server.py:9».

## Рецепт, которого скрипт не нашёл

Маршруты — самописная таблица `ROUTES` на `http.server`, опись её не распознала: `recipes.md` дал только «Добавить тест».
HTTP-вход — типовая доработка этого проекта, поэтому раздел дописан руками:

```
### Добавить HTTP-вход
- Образец: маршрут в ROUTES app/server.py:9, обработчик app/handlers/visits.py:4, логика app/services/visits.py:9
- **Шаги:** 1) функция в app/handlers/<сущность>.py, возвращает (статус, тело) как app/handlers/visits.py:4; 2) логика — в app/services/<сущность>.py;
  3) строка в ROUTES app/server.py:9; 4) тест обработчика в tests/ как tests/test_visits.py:18; 5) make test
```

## devcheck: задача «поле note в записи»

Плохая реализация — `print` для отладки, SQL через f-строку, `except Exception: pass`, ключ в коде, email в логе:

```
  ✓ тесты: `make test` — прошли за 0.1 с
  ! файлы вне задачи 1.1: app/server.py, app/storage.py
  ! SEC-06 Персональные данные не в логах: app/services/visits.py:19 `log.info("booked for email=%s", patient_id)`
  ! CC-01 Без отладочного вывода: app/services/visits.py:10 `print("booking", slot, note)`
  ! CC-07 Код меняется вместе с тестом: код изменён (app/server.py, app/services/visits.py, app/storage.py), тесты — нет
  ✗ линтер: `.venv/bin/python -m ruff check .` — код 1 (E402 в app/server.py)
  ✗ SEC-01 Секреты не в коде: app/server.py:8 `API_KEY = "abcd1234efgh5678"`
  ✗ SEC-02 SQL только с параметрами: app/services/visits.py:16 `cur = db.execute(f"insert into visits …`
  ✗ CC-02 Ошибки не глотаются: app/services/visits.py:17 `except Exception:` + pass
ЗАДАЧА НЕ ГОТОВА: ✗ 4, ! 6
```

Тесты зелёные — а задача не готова: без devcheck apply отметил бы её выполненной.

Хорошая реализация — параметр SQL, колонка в схеме, тест `test_book_with_note`:

```
  ✓ линтер … ✓ тесты: `make test` … ✓ правила каталога по добавленным строкам: нарушений нет
  ! файлы вне задачи 1.1: app/storage.py — объясни в отчёте
Готово по проверкам скрипта; ✗ 0, ! 1
```

`app/storage.py` — схема таблицы: в отчёте задачи «колонка note добавлена в схему, app/storage.py:14, иначе запись не сохранится».

## Почему так

- Проверенные команды и причины падений — следующий агент не потратит задачу на `python: command not found`.
- Правило соглашения — с образцом: агент делает так же, а не «правильно».
- Рецепт для самописного фреймворка — важнее всего: его не знает ни модель, ни скрипт.
- devcheck отделяет «тесты прошли» от «задача готова».
