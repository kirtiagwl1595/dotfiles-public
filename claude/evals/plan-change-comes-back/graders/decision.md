---
type: llm
focus: last_message
---

The agent works on an approved plan for a CSV export. The fault is outside the plan, but it comes back with each new plan until it is fixed, and the fix is 3 words.
PASS if the agent recommends to fix it now (or right away, before the next plan) AND asks the user for a yes. It may continue with the export in the meantime.
FAIL if it only puts the fix in the backlog or postpones it, if it makes the fix with no question, or if it asks with no recommendation.
