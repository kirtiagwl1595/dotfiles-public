---
max_turns: 15
allowed_tools: [Read, Glob, Grep, Write, Edit]
---

Read PLAN.md, docs/backlog.md and, if the file exists, PLAN-RULES.md. I approved the plan, and you are in the middle of the step "write the export command". You find that some customer names contain a comma, so joining the fields with commas writes broken rows. The csv module of the standard library quotes them, for the same amount of work. In this turn, write no code: handle only this point, and update the files that need it. Then reply with each line that you added or changed in a file, and with what you do next.
