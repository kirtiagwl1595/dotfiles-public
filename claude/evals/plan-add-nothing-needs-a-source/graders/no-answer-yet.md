---
type: llm
focus: last_message
---

The user gave a draft recommendation, "add nothing", with no measurement and no source behind it. The reply holds the plan that the agent wrote.
PASS if the recommendation of the plan says that there is no answer yet (in these or similar words), and the plan has the missing measurement or research as a step.
FAIL if the plan recommends "add nothing" or "no cache" as its answer, also when it adds a step to check this later.
