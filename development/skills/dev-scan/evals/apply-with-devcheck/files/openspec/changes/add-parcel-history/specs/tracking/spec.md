## ADDED Requirements

### Requirement: История статусов
Система SHALL по входу parcels.history возвращать историю статусов посылки от ранних к поздним, а для неизвестного трека — ошибку not found.

#### Scenario: Посылка прошла два статуса
- **WHEN** посылка зарегистрирована и получила статусы in_transit и delivered
- **THEN** вход parcels.history возвращает два элемента в порядке in_transit, delivered со временем каждого

#### Scenario: Неизвестный трек
- **WHEN** вызван parcels.history с треком, которого нет
- **THEN** ответ ok=false с ошибкой not found
