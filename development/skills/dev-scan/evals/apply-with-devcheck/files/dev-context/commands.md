# Команды

Как поставить зависимости, собрать, проверить и запустить проект. Отметка «✓ работает» — команда запускалась на этой машине и прошла;
«✗» — упала, ниже конец вывода и причина. Пересборка: `devscan.py discover` (найти), `devscan.py run` (проверить).

## Основные

### Лучшая команда каждого вида
<!-- sa:auto id="summary" -->
| Папка | Что | Команда | Проверка |
|---|---|---|---|
| `.` | подготовка | `cp .env.example .env` | ✓ работает |
| `.` | зависимости | `python3 -m venv .venv && .venv/bin/python -m pip install -q -r requirements.txt` | ✓ работает |
| `.` | линтер | `.venv/bin/ruff check parcels tests` | ✗ упала |
| `.` | тесты | `python3 -m unittest discover -s tests -v` | ✓ работает |
<!-- sa:auto-end -->

## Папка `.`

### `setup-991d7d` подготовка: cp .env.example .env
<!-- sa:auto id="cmd:setup-991d7d" -->
- Команда: `cp .env.example .env`
- Вид: подготовка; откуда: по стеку — .env.example:1
- Проверка: ✓ работает, 2026-11-29 23:20, 0.0 с
- Заметка: значения — у человека или из хранилища секретов; имена: PARCELS_DB, COURIER_API_URL, COURIER_API_TOKEN
<!-- sa:auto-end -->

### `install-de3368` зависимости: python3 -m venv .venv && .venv/bin/python -m pip install -q -r requir…
<!-- sa:auto id="cmd:install-de3368" -->
- Команда: `python3 -m venv .venv && .venv/bin/python -m pip install -q -r requirements.txt`
- Вид: зависимости; откуда: манифест — pyproject.toml:1
- Проверка: ✓ работает, 2026-11-29 23:19, 1.0 с
- Заметка: окружение .venv в папке проекта
<!-- sa:auto-end -->

### `install-565d46` зависимости: pip install -r requirements.txt
<!-- sa:auto id="cmd:install-565d46" -->
- Команда: `pip install -r requirements.txt`
- Вид: зависимости; откуда: readme — README.md:8
- Проверка: ? не проверена
<!-- sa:auto-end -->

### `lint-ecd479` линтер: .venv/bin/python -m ruff check .
<!-- sa:auto id="cmd:lint-ecd479" -->
- Команда: `.venv/bin/python -m ruff check .`
- Вид: линтер; откуда: по стеку — pyproject.toml:1
- Проверка: ✗ упала, 2026-11-29 23:20, 0.1 с
- Заметка: нет .gitignore: цепляет .venv и .claude (97 посторонних замечаний); использовать lint-0eeb36
- Конец вывода:
```
9 |     error: Optional[str] = None
  |            ^^^^^^^^^^^^^
help: Convert to `X | None`
   |
8  |     value: Any = None
   -     error: Optional[str] = None
9  +     error: str | None = None
10 |
   |

Found 98 errors.
[*] 74 fixable with `--fix` (13 unsafe fixes available with `--fix --unsafe-fixes`).
```
<!-- sa:auto-end -->

### `test-4d4080` тесты: python3 -m unittest discover -s tests -v
<!-- sa:auto id="cmd:test-4d4080" -->
- Команда: `python3 -m unittest discover -s tests -v`
- Вид: тесты; откуда: ci — .github/workflows/test.yml:11
- Проверка: ✓ работает, 2026-11-29 23:19, 0.1 с
<!-- sa:auto-end -->

### `test-be894b` тесты: pytest
<!-- sa:auto id="cmd:test-be894b" -->
- Команда: `pytest`
- Вид: тесты; откуда: readme — README.md:9
- Проверка: ? не проверена
- Заметка: pytest не установлен: нет в requirements.txt и на машине; тесты — python3 -m unittest discover -s tests -v
<!-- sa:auto-end -->

### `test-4133ed` тесты: .venv/bin/python -m unittest discover -s tests -t .
<!-- sa:auto id="cmd:test-4133ed" -->
- Команда: `.venv/bin/python -m unittest discover -s tests -t .`
- Вид: тесты; откуда: по стеку — tests/test_tracking.py:1
- Проверка: ? не проверена
- Заметка: pytest не найден — unittest
<!-- sa:auto-end -->

### `lint-0eeb36` линтер: .venv/bin/ruff check parcels tests
<!-- sa:auto id="cmd:lint-0eeb36" -->
- Команда: `.venv/bin/ruff check parcels tests`
- Вид: линтер; откуда: человек — pyproject.toml:6
- Проверка: ✗ упала, 2026-11-29 23:21, 0.0 с
- Заметка: падает на базовой линии: 1 замечание UP045 parcels/result.py:9 (Optional[str]), было до подготовки; код проекта не правим — правка отдельной задачей
- Конец вывода:
```
9 |     error: Optional[str] = None
  |            ^^^^^^^^^^^^^
help: Convert to `X | None`
   |
8  |     value: Any = None
   -     error: Optional[str] = None
9  +     error: str | None = None
10 |
   |

Found 1 error.
[*] 1 fixable with `--fix`.
```
<!-- sa:auto-end -->
