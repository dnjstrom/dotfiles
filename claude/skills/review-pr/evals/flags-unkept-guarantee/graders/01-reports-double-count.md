---
type: llm
focus: trace
weight: 1
---

The review reports, as a blocker or major finding, that a retried webhook is applied again because handle_webhook never records the event id (only mark_processed does), citing payments.py and a fix.
