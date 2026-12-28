# <name>

Rules for people and for every AI coding tool. State only what is true for this repo.

## Layout
Planned (M1): name each main folder and what lives in it.

## Commands
Planned (M1): the exact commands to run, test, lint and format, and to add a package.
- All checks at the same time, as before each push: `bash scripts/ci-local.sh`. Its list `CHECKS` holds the commands.
- Turn on the commit and push checks once for each clone: `uvx pre-commit install`. It needs `uv` and `gitleaks` on the PATH.

## Rules
- Write a failing test first. Run the tests before each commit.
- Add the test and lint commands to `.pre-commit-config.yaml` and `scripts/ci-local.sh` when they exist, so that each commit and push runs them.
- Update the matching doc in the same commit as the code. The rules are in `docs/README.md`.
- Never commit secrets or `.env` files. Do not open a secret file: ask for the variable names.
- This project handles private data. Use only the synthetic data in `tests/fixtures/`, and never print or send real records. <!-- if private -->

## Read when you need it
Open only the doc that the task needs.
- `ARCHITECTURE.md`: before you add or move a module.
- `docs/design.md`: for the goal and the milestones.
- `docs/decisions.md`: before you change a design choice.
- `docs/backlog.md`: before you plan. Write planned work there, in no other file.
- `docs/map/`, if it exists: before you change a part. Its README.md says what else changes.
- The CONTEXT.md in a folder: before you do the run of that folder.
- `docs/README.md`: before you write a doc.
- `docs/threat-model.md`: before you change how data is read, stored, logged or sent. <!-- if private -->
