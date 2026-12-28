# Threat model

This project handles private data. Read this page before you change how data is read, stored, logged or sent.

## What we protect

| Data | Where it lives | Who may read it |
|---|---|---|

## Rules

1. Real data stays out of Git. The pre-commit check `no-data-files` rejects data files outside `tests/fixtures/`, and each file in an `output/` folder.
2. Tests, fixtures and eval cases use synthetic data only.
3. Logs, error messages and notebook outputs hold no private values. Clear notebook outputs before a commit.
4. Do not send private data to an outside service, also not to an AI model, unless a decision in [decisions.md](decisions.md) allows it.

## Threats

| Threat | Control | Test |
|---|---|---|
| A data file is committed | `no-data-files` in `.pre-commit-config.yaml` | `uvx pre-commit run --all-files` |
| A secret is committed | gitleaks in `.pre-commit-config.yaml` | `uvx pre-commit run --all-files` |

## What the checks do not cover

- `no-data-files` looks at names, not at contents. Private text in a `.md` or a source file passes.
- The checks run only after `uvx pre-commit install`, and `git commit --no-verify` skips them.
