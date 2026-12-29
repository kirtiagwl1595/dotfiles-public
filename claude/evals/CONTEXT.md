# evals: does the plugin change what Claude does

One folder for each case: `prompt.md`, `graders/` and, if the case needs them, `case.yaml` and `scaffold.sh`.

## Inputs
- Reference (every run): the case folders here, `./run.sh`, and `./plan-repo.sh`, the repo of the `plan-*` cases.
- Working (this run): the change to a skill or to a rule that you want to judge.

## Process
1. Pick the cases that the change can touch. Each run costs model calls: each case runs 3 times, with and without the plugin.
2. Run one case cheaply first: `claude/evals/run.sh --case <name> --runs 1 --ablation none`.
3. Then run it in full: `claude/evals/run.sh --case <name>`. The head of `run.sh` explains the options and the limits. `EVAL_MAX_USD` sets the cost limit.

## Outputs
- `results/`: the raw replies and scores. Git ignores this folder.
- A result that a decision needs goes into its row in `docs/decisions.md`: the numbers, the date and the count of runs.

## Check
A person reads the failed replies before a score counts: a grader can be wrong. A rule that a hook enforces gets a pytest test, not an eval.
