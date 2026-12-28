---
name: new-project
description: Starts a new project; a Python data project by default (local uv .venv, Jupyter kernel), or Rust or another language when the user asks for it; tests, git, and a private repo on GitHub or GitLab. Use when the user asks to create, start, scaffold or set up a new project or repo.
---

# New project

Works on macOS, Linux and Windows (Git Bash). Run each command alone: on Windows, and for any command outside the sandbox, a chain is denied.

Every project gets the same standard: `AGENTS.md` holds the rules for every AI coding tool, and tests and pre-commit check the result, whichever tool wrote it. The folder rules are in `${CLAUDE_PLUGIN_ROOT}/LAYOUT-RULES.md`: make only folders that have a job now. `scaffold.py` writes the files and never overwrites one that has content.

`SCAFFOLD` below means `bash "${CLAUDE_PLUGIN_ROOT}/hooks/py.sh" ../scaffold.py`. It finds a working Python 3.9+ on all 3 systems. On native Windows it writes no `.claude/settings.json`: there is no sandbox there, so Bash allow rules would run commands with no question.

1. Ask what the request does not say, in one message:
   - The project name (kebab-case). Location: `~/git/<name>` (the folder name that the user keeps repos in, if it differs).
   - "Does it handle private data?" On a yes, add `--private` to the `SCAFFOLD` command: threat model, synthetic fixtures, and a commit check that rejects data files.
   - Python only: "Does it call an LLM?" On a yes, add `--evals`: golden examples in `evals/`.
   - "Local or remote?" For private data, the default is local: create no remote repo unless the user asks for one.

   The language is Python (steps 2 to 5). Use the section "Rust project" only when the user asks for Rust, and the section "Any other language" only when the user names another one.
2. Python: create it:
   ```
   mkdir -p ~/git/<name>
   cd ~/git/<name>
   uv init --quiet --app --no-package --python 3.12
   uv add --dev ipykernel ruff pytest pytest-xdist
   uv run python -m ipykernel install --user --name <name> --display-name "Python (<name>)"
   ```
3. Python: add the pytest settings: `cat "${CLAUDE_PLUGIN_ROOT}/templates/pyproject-pytest.toml" >> pyproject.toml`. Then add the standard: `SCAFFOLD python ~/git/<name>` (AGENTS.md, CLAUDE.md, ARCHITECTURE.md, .pre-commit-config.yaml, .github/, docs/, src/, tests/ with test_docs.py and test_smoke.py, data/, notebooks/; with `--evals` also evals/).
   - If the project calls an LLM: `uv add --dev anthropic`, and point `predict()` in `evals/test_evals.py` at the real code.
4. Python: add the data packages the user names (default: `uv add pandas numpy matplotlib seaborn`).
5. Python: `uv run pytest -q` must pass. Then `uvx pre-commit install`. It turns on the commit checks and the local CI: `scripts/ci-local.sh` runs all checks at the same time before each push.
6. Fill in the goal and the non-goals in `docs/design.md` from what the user said. Do not invent any.
7. First commit on `main` is allowed here only. Run `git add -A`, then `git commit -m "Initial project"` as two commands. The pre-commit config runs `gitleaks`: if `gitleaks` is not installed, tell the user, or remove that hook from `.pre-commit-config.yaml`.
8. Local project: stop here with Git. The push hook then never runs, but the commit hooks run the same checks. Remote project: **ask** before creating the remote repo (it publishes code). On the user's yes, run one of these from the project folder:
   - GitHub: `gh repo create <name> --private --source . --remote origin --push`
   - GitLab: `glab repo create <name> --private --defaultBranch main --skipGitInit`, then `git remote add origin <the URL it prints>` and `git push -u origin HEAD`. For a self-hosted GitLab, set `GITLAB_HOST` first.
9. Switch to a branch for the real work: `git switch -c feature/<first-task>`.

## Outside the sandbox
On macOS and Linux the sandbox denies writes to `~/git/<name>` from another folder, and writes to `.git/hooks/` and `.claude/settings.json`. If a command fails with "Operation not permitted", run that one command outside the sandbox: it asks the user. This applies to `SCAFFOLD`, `uvx pre-commit install` and the commit. A second `SCAFFOLD` run is safe: it keeps what is there.

The sandbox does not open crates.io, so the first `cargo` command that downloads a crate asks to run outside the sandbox.

## Rust project
Only when the user asks for Rust. Use this instead of steps 2 to 5. It needs `cargo` (install it with rustup); with no `cargo`, say so and stop. On Windows it also needs the Visual Studio C++ Build Tools with the C++ workload: without them, `cargo test` finds no linker.
1. Add the standard first: `SCAFFOLD rust ~/git/<name>`. It writes AGENTS.md, CLAUDE.md, ARCHITECTURE.md, docs/, .pre-commit-config.yaml, and `src/main.rs` with the crate-root attributes `#![forbid(unsafe_code)]` and `#![deny(clippy::unwrap_used, clippy::expect_used)]` and one test.
2. Then create the crate around it: `cargo init --bin ~/git/<name>`. It keeps the `src/main.rs` that is there. Do not use `cargo new`: it stops when the folder exists.
3. In `~/git/<name>`, add the release profile: `cat "${CLAUDE_PLUGIN_ROOT}/templates/cargo-release-profile.toml" >> Cargo.toml` (strip, lto, codegen-units = 1, panic = "abort").
4. These 3 must pass: `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, `cargo test`. Then `uvx pre-commit install`, which also turns on the local CI (`scripts/ci-local.sh`, at each push). With `cargo-nextest` installed, it runs the test files side by side.
5. Go on with step 6 above. `Cargo.lock` is committed; `target/` stays ignored (`cargo init` writes `.gitignore`).
6. New code follows `${CLAUDE_PLUGIN_ROOT}/rules/rust.md` and comes with tests.

## Any other language
Only when the user names the language (Node, Go, R, Java and so on). Use this instead of steps 2 to 5.
1. Add the standard: `SCAFFOLD other ~/git/<name>`. Then run the language's own init command in that folder, and `git init` if it did not. Check that `.gitignore` covers the dependency and build folders of this language before `git add -A`.
2. Replace each `Planned (M1)` line in `AGENTS.md` with the real layout and the real run, test, lint and format commands. Run each command before you write it down.
3. Add the test and lint commands to `.pre-commit-config.yaml` as `language: system` hooks, in the shape of `templates/rust-project/.pre-commit-config.yaml`. Add them also to the list `CHECKS` in `scripts/ci-local.sh`, one in each line: while it is empty, each push stops.
4. Write one test that passes, then `uvx pre-commit install`. Go on with step 6 above.

Never `pip install`. Never commit `data/raw/` or `.env`.
