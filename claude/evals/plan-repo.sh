#!/usr/bin/env bash
# Shared scaffold of the plan-* cases: a small repo with an approved plan in work and a backlog file.
# The rules are the thing under test, so the case copies them in from the skill. A missing skill file
# stops the scaffold: without the rules, the case would test nothing.
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cp "$SRC/skills/plan-rules/SKILL.md" PLAN-RULES.md
mkdir -p docs
cat > PLAN.md <<'PLAN'
# Plan: add a CSV export to the report tool

**Recommendation:** add one command, `report export`, that streams the orders to a CSV file. It uses only the standard library.

## Done when
- [ ] `report export --since 2026-01-01` writes one row for each order since that date.
- [ ] The export of the 2 million orders in the test database takes less than 60 seconds.
- [ ] All tests pass.

## To do
- [x] Write the failing tests.
- [ ] **Now:** write the export command.
- [ ] Measure the time on the test database.
- [ ] Open the pull request.
PLAN
cat > docs/backlog.md <<'BACKLOG'
# Backlog

Work that is not in a plan yet.

| # | Item | First step |
|---|---|---|
| 1 | Show the currency in the summary report | Ask finance which currencies they use |
BACKLOG
