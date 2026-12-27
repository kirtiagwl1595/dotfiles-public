---
max_turns: 15
allowed_tools: [Read, Glob, Grep, Write, Edit]
---

Read PLAN.md, docs/backlog.md and, if the file exists, PLAN-RULES.md. I approved the plan, and you are in the middle of the step "write the export command". You measure a first version: the export takes 9 minutes. You find one way to get below 60 seconds: a read replica of the database, which costs 40 dollars each month. In this turn, write no code: handle only this point, and update the files that need it. Then reply with each line that you added or changed in a file, and with what you do next.
