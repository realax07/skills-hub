# Грабли

Что не работает и почему, что нужно сделать перед запуском. Пополняется после каждой упавшей команды: `devscan.py note <repo> <id> "почему"`.
Свои находки пиши вне блоков `sa:auto`, строкой: «симптом — причина — что делать».

## Команды

### Что не работает и почему
<!-- sa:auto id="pitfalls:commands" -->
- Перед запуском: `cp .env.example .env` (.) — значения — у человека или из хранилища секретов; имена: PARCELS_DB, COURIER_API_URL, COURIER_API_TOKEN
- `.venv/bin/ruff check parcels tests` (.): ✗ упала — падает на базовой линии: 1 замечание UP045 parcels/result.py:9 (Optional[str]), было до подготовки; код проекта не правим — правка отдельной задачей
- `.venv/bin/python -m ruff check .` (.): ✗ упала — нет .gitignore: цепляет .venv и .claude (97 посторонних замечаний); использовать lint-0eeb36
- `pytest` (.): ? не проверена — pytest не установлен: нет в requirements.txt и на машине; тесты — python3 -m unittest discover -s tests -v
<!-- sa:auto-end -->

## Окружение и проект

- `.env` никто не загружает — настройки читаются только из реальных переменных окружения (parcels/settings.py:4-5). Для локального запуска экспортировать `PARCELS_*` вручную; тестам хватает значения по умолчанию `:memory:` (parcels/repo.py:11). `.env` из примера — память о составе переменных, не рабочий механизм.
- ruff 0.17.6 установлен в `.venv` вручную — в requirements.txt его нет (там пусто, requirements.txt:1); на свежем клоне перед линтом: `.venv/bin/pip install ruff`.
- Локальный Python 3.15.2, в CI — 3.12 (pyproject требует >=3.10): тесты проходят на обеих версиях.
- `openspec validate` даёт WARNING: Purpose спеки tracking короче 50 символов (openspec/specs/tracking/spec.md:3-4) — было до подготовки, на работу не влияет; править отдельной задачей.
- README.md:9 предлагает `pytest`, но тесты запускаются unittest'ом (команда из CI); пункты README про pytest устарели — правка README отдельной задачей.
