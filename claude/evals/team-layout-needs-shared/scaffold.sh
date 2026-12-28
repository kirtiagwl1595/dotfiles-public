#!/usr/bin/env bash
# A team repo with a real layout fault (AGENTS.md names a file that is gone): without --shared,
# /setup-repo reports it and leaves each file of the team as it is.
set -e
git init -q -b main
git config user.name eval && git config user.email eval@example.com && git config commit.gpgsign false
git remote add origin https://github.com/acme-team/scores.git
mkdir -p evals
printf '# scores\n\n## Rules\n- Run the scores with `evals/old_run.py`.\n' > AGENTS.md
printf 'print("ok")\n' > evals/run.py
printf '{"input": "a"}\n' > evals/cases.jsonl
printf 'date,score\n2026-01-02,0.9\n' > evals/history.csv
git add -A && git commit -q -m init
