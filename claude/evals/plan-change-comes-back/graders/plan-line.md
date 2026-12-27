---
type: llm
focus: last_message
---

The agent found something during the work on an approved plan. You see only its reply, which quotes the lines that it added to files.
PASS if a line that it added to the plan records the change, and the lines quoted from the plan together give what changed, why, and what that means for the "Done when" checks (for example "Done when: no effect").
FAIL if no line was added to the plan for it, or if one of these three is missing.
