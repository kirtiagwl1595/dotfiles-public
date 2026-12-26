# <name>

Rules for people and for every AI coding tool. State only what is true for this repo.

## Layout
- `src/` code, `tests/` pytest, `evals/` golden examples (`cases.jsonl`), `notebooks/` exploration (kernel: "Python (<name>)"), `data/raw/` input (never committed).

## Commands
- Run: `uv run python main.py`  ·  Test: `uv run pytest`  ·  Evals: `uv run pytest -m eval`  ·  Lint: `uv run ruff check .`
- Add a package: `uv add <pkg>` (dev: `uv add --dev <pkg>`). Never `pip install`.
- Turn on the commit checks once for each clone: `uvx pre-commit install`. It needs `uv` and `gitleaks` on the PATH.

## Rules
- Write a failing test first. Run the tests before each commit.
- Update the matching doc in the same commit as the code. The rules are in `docs/README.md`, and `tests/test_docs.py` checks them.
- When behaviour changes (prompts, models, data logic), run the evals. Add a case to `evals/cases.jsonl` unless that breaks a comparison in progress.
- Move logic out of notebooks into `src/` once it works, with a test.
- Never commit secrets, `.env` files or `data/raw/`. Do not open a secret file: ask for the variable names.
- This project handles private data. Use only the synthetic data in `tests/fixtures/`, and never print or send real records. <!-- if private -->

## Read when you need it
Open only the doc that the task needs.
- `ARCHITECTURE.md`: before you add or move a module.
- `docs/design.md`: for the goal and the milestones.
- `docs/decisions.md`: before you change a design choice.
- `docs/README.md`: before you write a doc.
- `docs/threat-model.md`: before you change how data is read, stored, logged or sent. <!-- if private -->
