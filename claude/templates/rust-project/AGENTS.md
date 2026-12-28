# <name>

Rules for people and for every AI coding tool. State only what is true for this repo.

## Layout
- `src/` code (`main.rs`, unit tests in the module), `tests/` integration tests, `docs/` docs.

## Commands
- Run: `cargo run`  ·  Test: `cargo test`  ·  Lint: `cargo clippy --all-targets -- -D warnings`  ·  Format check: `cargo fmt --check`
- After each edit: `cargo check`. Compiler errors are the fastest feedback.
- Add a crate: `cargo add <crate>`. Prefer the standard library first.
- All checks at the same time, as before each push: `bash scripts/ci-local.sh`. Its list `CHECKS` holds the commands.
- Turn on the commit and push checks once for each clone: `uvx pre-commit install`. It needs `uv` and `gitleaks` on the PATH.

## Rules
- Write a failing test first. Before each commit: `cargo fmt --check`, then clippy, then `cargo test`. The pre-commit hooks run the same 3 checks.
- Update the matching doc in the same commit as the code. The rules are in `docs/README.md`.
- No `unwrap()` or `expect()` in code that ships. Return `Result` and use `?`. Tests may use them.
- On an error, print a message and exit with a code. Never panic.
- Keep `#![forbid(unsafe_code)]` in the crate root.
- Fix the cause of a lint. Do not silence it with `#[allow]` unless a comment says why.
- `Cargo.lock` is committed.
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
