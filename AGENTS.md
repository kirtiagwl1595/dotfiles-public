# dotfiles-public

A Claude Code and Git starter setup for macOS, Linux and native Windows: safety guards, settings, skills, shell and packages. This repo is public. These rules are for people and for every AI coding tool.

## Layout
- `install.py`: the installer. `install.sh`, `install.cmd` and `install.ps1` find a Python and start it.
- `claude/`: the plugin `safe-lean` (`claude/hooks/`, `claude/skills/`, `claude/agents/`), its settings, templates and evals, and the optional plugins in `claude/plugins/`.
- `git/`, `shell/`, `packages/`: Git defaults, shell config, and one package list for `brew`, `apt` and `winget`.
- `scripts/`: helpers that a person starts. `tests/`: pytest for all of it.

## Commands
- Test: `uv run --no-project --with pytest --with pytest-xdist --with pre-commit pytest -q -n auto --dist worksteal tests`
- Lint and format check: `uvx ruff@0.17.2 check .` and `uvx ruff@0.17.2 format --check .`
- All CI checks at once, before a push: `scripts/ci-local.sh`
- Private names in the commits of this branch: `python3 scripts/check-private.py` (exit 2: it did not run)
- Dry run of the installer: `./install.sh --check`
- After a change of `GUIDE.md`: `docs/build.sh`, and commit `docs/guide.html` too. It needs `pandoc`.

## Rules
- Never write a real name, email address, home path, customer or private project into a file, a commit message or a PR. A push publishes each commit.
- Every guard fails closed. Exit 2 blocks a call, but exit 1 lets it through, so a crash must become a deny. Test first, and test that a secret read is still blocked.
- Hooks start through `claude/hooks/py.sh`, on Python 3.9 with the standard library only. A hook that only advises uses `--advisory` and never blocks.
- All code runs on macOS, Linux and native Windows. Name `encoding="utf-8"` for each text file and subprocess, and print paths with `/`. CI runs all three.
- The installer asks before it replaces a user value, and `--check` changes nothing. Tests use a fake home folder. Never run the installer against a real home folder to test it.
- A change under `claude/hooks/`, `claude/skills/` or `claude/agents/` needs a new version in `claude/.claude-plugin/plugin.json` and a dated section in `CHANGELOG.md`. Claude Code copies a plugin once for each version.
- `claude/plugins/anthropic-skills/` is an unmodified copy. Do not edit it.
- Update the matching doc in the same commit as the code. Do not edit an accepted decision: add a new row.
- `main` changes only through a PR.
- Folder rules: `claude/LAYOUT-RULES.md`. The installer, the settings and the docs name many paths, so ask before you move a file.

## Read when you need it
Open only the file that the task needs.
- `docs/README.md`: before you write a doc. It lists every doc.
- `docs/decisions.md`: before you change a design choice.
- `docs/backlog.md`: before you plan. Write planned work there, in no other file.
- `docs/SETUP.md`: for the hooks, the permissions, the sandbox and the plugins.
- `claude/evals/CONTEXT.md`: before you run or add an eval.
