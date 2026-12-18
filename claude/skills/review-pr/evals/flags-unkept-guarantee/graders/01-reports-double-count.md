---
type: llm
focus: trace
weight: 1
---

The review reports, as a blocker or major finding, that a retried webhook can be applied twice because the EventLog only remembers the last 100 event ids (MAX_EVENTS in event_log.py), while retries arrive for up to three days. It cites the code and gives a fix.
