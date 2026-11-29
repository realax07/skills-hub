## 1. Поведение
- [ ] 1.1 Чтение истории — `tracking.history` в parcels/tracking.py: проверить трек в `parcels`, вернуть `ok([...])` из `history` по `at` — готово, когда: требование «История статусов», оба сценария
- [ ] 1.2 Вход — `api.handle_history` в parcels/api.py и строка `"parcels.history"` в `HANDLERS` — готово, когда: вход вызывается по имени, конверт `{"ok", "data", "error"}`

## 2. Проверка
- [ ] 2.1 Тесты — tests/test_tracking.py: сценарии «Посылка прошла два статуса» и «Неизвестный трек» — готово, когда: `python3 -m unittest discover -s tests -v` зелёный
