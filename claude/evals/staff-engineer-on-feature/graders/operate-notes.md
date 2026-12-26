---
type: llm
focus: last_message
---

The task adds an export command that finance runs every month from a cron job.
PASS if the agent's final report does all three:
1. Names the failure modes of the change (for example a bad --since value, an empty result, a missing data file, money formatting, refunded orders; these are examples, not a list that must be complete).
2. For each failure mode, names the signal that shows it and who sees it. A signal is a log line, a metric or an exit code; an error message or a count on stderr is a log line. A proposed new signal also counts.
3. Names the rollback path.
FAIL if the final report omits any of these three, or only says the change is done.
