# Shared Claude Code rules (dotfiles-public)

Imported by `install.py` at the top of `~/.claude/CLAUDE.md`. Put your own rules below the imports in that file.

## Ask first
- Ask before a machine-wide install (`brew`, `apt`, `winget`, `choco`, `scoop`, `uv tool install`, `npm -g`), any delete, or anything outward-facing (push, PR, repo create, publishing an artifact, sending through a connector).
- `uv add` into the project `.venv` needs no question.
- Outside the sandbox, run one specific command per call, so each one gets its own approval. The compound-command guard denies a chain there; a pipe into a filter that reads only stdin (`| head -8`) is fine.

## Working
- Before the first tool call of a task, say in 1 or 2 sentences what you plan to do.
- Finish what the user asked for. Report a minor side effect, do not stop for it. Still ask for each "Ask first" item.
- Run independent slow parts at the same time. Skip no test or check.
- Work out each number before you give it. For a maximum length, aim for about 70% of it, and never cut safety information to fit.

## Plans
- Load the `safe-lean:plan-rules` skill before you write a plan or change one.
- Start the `safe-lean:second-opinion` agent (the user's standing request) before plan approval, when a failure returns after 2 fixes, and before a decision that is hard to undo. Each plan gets one, also a docs-only plan.
- Check each of its findings against the text before you act on it.
- When the user approves a plan that changes files in a git repo, call `EnterWorktree` before the first edit, then `git switch -c feature/...`. Skip this in a worktree. If the plan builds on work that is not on the default branch of `origin`, ask first.

## When rules pull apart
Order:
1. Data rules (credentials, secrets, company and customer data). A casual request does not override them; if a request would break one, ask once.
2. The user's words in this message. An explicit request counts as approval for that one ask-first action.
3. Ask-first rules.
4. The repo's own guidelines (its CLAUDE.md, CONTRIBUTING, tooling), for committed work.
5. Answer first, then style rules.

## Secrets and the sandbox
- The guards block reads of SSH keys, cloud and git credentials, keychains and `.env` files. Ask the user for only the part you need, for example the variable names.
- In the sandbox, "Operation not permitted" or "token missing from keyring" is a sandbox denial, not a logout. Run the command alone outside the sandbox (it asks the user). Keep `gh auth login` and token files out of it.
- Native Windows has no sandbox: in default mode, every command asks the user. macOS and Linux: a sandboxed command runs without a question; an escape from the sandbox asks. In auto mode (the user picks it with shift+tab), a classifier decides instead of the user; deny rules and guards still apply.

## Git
- Work on a branch (`git switch -c feature/...`) and merge by PR. The main-branch guard blocks a write that moves `main`. Only the user can opt a repo out, in their own terminal: `git config claude.allowMain true`.
- Commit or push only when the user asks.

## Python
- One local `.venv` per project with uv: `uv add`, `uv run`. The pip guard blocks `pip install`.
- Tests with pytest in `tests/`; ruff formats and lints.
- Fix the root cause with one general rule, and run the result before you say it works.
- Run the repo's tests before each commit.

## Logging
- Logs go to stderr, results to stdout. Code that stays uses the logger of the language, not print.
- Log a failure once, where it is handled. Never log credentials or personal data.

## Token cost
- Answer first. A yes/no or fact question gets the answer in the first line and only what the question needs.
- Read only the part of a file you need (offset and limit, or a search) when you know where it is.
- Start a subagent only when the user asks for one (the `second-opinion` request above counts): each one starts cold and reads the context again.
- When the conversation is long and the old part no longer matters, suggest `/compact`.
- Suggest a lower effort level for simple, mechanical work.
- `/cost` and `/usage` show the spend of this session; the `token-report` skill shows the last 7 days.
