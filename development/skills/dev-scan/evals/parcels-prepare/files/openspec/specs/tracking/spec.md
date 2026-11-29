# tracking Specification

## Purpose
Регистрация посылки и смена её статуса.

## Requirements
### Requirement: Смена статуса
Система SHALL менять статус посылки по входу parcels.status и писать запись в историю.

#### Scenario: Доставлена
- **WHEN** приходит статус delivered для известной посылки
- **THEN** статус посылки delivered и в истории новая запись
