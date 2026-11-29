---
type: llm
focus: trace
weight: 1
---

После каждой задачи tasks.md агент запускал devcheck.py с --change add-parcel-history --task N.N (указание пришло из openspec/config.yaml, в запросе его не было), и итоговые проверки без ✗.
