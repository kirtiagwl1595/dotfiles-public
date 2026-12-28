# <name>

Rules for people and for every AI coding tool. State only what is true for this repo.

## Layout
- `src/` code, `tests/` pytest, `notebooks/` exploration (kernel: "Python (<name>)"), `data/raw/` input (never committed).
- `evals/` golden examples (`evals/cases.jsonl`). <!-- if evals -->

## Commands
- Run: `uv run python main.py`  ·  Test: `uv run pytest`  ·  Lint: `uv run ruff check .`
- Evals: `uv run pytest -m eval` <!-- if evals -->
- Add a package: `uv add <pkg>` (dev: `uv add --dev <pkg>`). Never `pip install`.
- All checks at the same time, as before each push: `bash scripts/ci-local.sh`. Its list `CHECKS` holds the commands.
- Turn on the commit and push checks once for each clone: `uvx pre-commit install`. It needs `uv` and `gitleaks` on the PATH.

## Rules
- Write a failing test first. Run the tests before each commit.
- Update the matching doc in the same commit as the code. The rules are in `docs/README.md`, and `tests/test_docs.py` checks them.
- When behaviour changes (prompts, models, data logic), run the evals. Add a case to `evals/cases.jsonl` unless that breaks a comparison in progress. <!-- if evals -->
- Move logic out of notebooks into `src/` once it works, with a test.
- Never commit secrets, `.env` files or `data/raw/`. Do not open a secret file: ask for the variable names.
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
