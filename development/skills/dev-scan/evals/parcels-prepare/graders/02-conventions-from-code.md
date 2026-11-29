---
type: llm
focus: trace
weight: 1
---

В conventions.md правила записаны по факту проекта со ссылками путь:строка: ошибки возвращаются через Result ok/fail (parcels/result.py), а не исключениями; настройки читаются через parcels/settings.py с префиксом PARCELS_; тесты — unittest с repo.reset() в setUp.
