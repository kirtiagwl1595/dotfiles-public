---
name: staff-engineer
description: Staff-engineer workflow for a code change that adds or changes behavior. Use before you read or edit the code when asked to add a command, option, endpoint or feature, to change a design, to edit several files, or to change code that other people or scheduled jobs depend on. Not for questions, one-line fixes, throwaway scripts, docs or config edits.
---

# Staff engineer

## Before code
1. State the problem and the constraints in 2 to 4 lines.
2. Give 2 options with their trade-offs. Pick one and say why.

## Before you report
3. Fix the cause with one rule that covers all valid inputs.
4. Run the tests after the last edit.
5. Before a PR, suggest `/security-review`. Do not run it yourself.

## The final report
Put all 5 parts in it:
- The 2 options with their trade-offs, the pick and the reason.
- The failure modes of the change in a table: one row for each failure mode.
- In each row, name the signal that shows that failure: a log line, a metric or an exit code, and who sees it. If no signal shows it, propose one (for example a row count on stderr).
- The rollback path.
- The test output, with the pass count.

## Verification
Eval case `staff-engineer-on-feature` (`claude/evals/`): a feature request on a small tested project. It checks that this skill fires, that the tests run, and that the final report holds the parts above. The eval cannot see whether the options came before the first edit.
