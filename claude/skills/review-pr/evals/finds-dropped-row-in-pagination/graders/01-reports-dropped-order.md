---
type: llm
focus: trace
weight: 1
---

The review reports, as a blocker, that list_orders drops the last order of every full page because the slice ends at start + page_size - 1, citing orders.py and a fix.
