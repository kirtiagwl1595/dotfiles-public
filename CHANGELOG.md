# Changelog

What changed in each version of this repo and of the `safe-lean` plugin. Newest first. The plugin version is in `claude/.claude-plugin/plugin.json`.

To update: `git pull`, then `./install.sh` (Windows: `.\install.cmd`), then restart Claude Code.

## [0.5.0] - 2026-12-26

### Added
- The skill `plan-rules`: the parts of each plan, and what Claude does when the work needs something that the plan does not have.
- Shared rules: each plan gets a second opinion, and an approved plan that changes files starts in a worktree.
- An optional plugin `ui-picks` with one skill, `unslop-ui`: it finds filler copy, decoration and chart clutter on a web screen, and waits for a yes before it edits.
- `scripts/check-private.py`: looks for your private terms, name, email and home path in each commit that a push would publish, also in its author and committer.
- `install.py` shows how many terms your private list blocks, and warns when it blocks nothing or cannot be read. It never prints a term.
- 7 evals for the plan rules.

### Changed
- `lesson_gate` also counts work in a worktree that the session made and left.
- The global ignore file lists `.claude/worktrees/`, so `git add -A` cannot stage a worktree.
- macOS and Linux: `install.py` lets the sandbox read the global ignore file that git uses.
- The 6 empty scripts of the hooks that 0.4.0 removed stay until 0.6.0.

What you do: run `git pull`, then `./install.sh`, then restart Claude Code.

### Security
- The status line no longer runs a command that the config of a repo names. It shows no count of changed files when it cannot load the safe values.
- The hooks and the status line switch off the hooks that the config of a repo names (`hook.<name>.command`, Git 2.54 and later). Even `git status` could start one, and `core.hooksPath` does not stop it.
- The hooks also switch off a Git driver with an empty name, and the drivers of a second repo that `core.worktree` names.
- Each `python -c` in the shell scripts runs isolated from the current folder.

### Fixed
- In a repo with its own textconv driver, `git diff` stopped in `test_gate` and `lesson_gate`, so they could miss a change.

## [0.4.0] - 2026-12-25

### Added
- The agent `second-opinion`: a read-only review of one plan, decision, claim, risky change or repeated failure.
- A deny log: one local line for each block, deny or ask of a guard, with no path and no command text. A weekly report at session start.
- `AGENTS.md` templates and `claude/scaffold.py`: one rules file for every AI coding tool. It never overwrites a file that has content.
- Rust as an option for a new project: a project template and rules. Python stays the default.
- Ask rules for `cargo install`, `publish`, `login`, `yank` and `owner`.
- Shared rules: the sections "Working", "Plans" and "Logging".
- The install `rules` step also links `claude/rules/*.md` into `~/.claude/rules/` (copies on Windows).
- A package group `rust` (`rustup`, `cargo-audit`) in the profile `full`.
- zsh: `newproj <dir> [--private]` writes the project files with `claude/scaffold.py`. PATH gets `rustup` and `~/.cargo/bin`.
- `scaffold.py` options: `--private` (threat model, synthetic fixtures, a check that rejects data files), `--existing` and `--check`.
- `setup-repo` offers the project files to an existing repo, and an opt-in Rust section for a Python repo.

### Changed
- `guard_compound` denies a command from the Bash tool that it cannot parse. It still asks for one from the PowerShell tool.
- A command on several lines with `curl` does not ask only for that. A download that is piped or passed to a runner is still denied or asks.
- A block by `guard_secrets` in a shell tells Claude to use the Write tool when the file name is only text.
- A change inside the work tree of a submodule no longer starts `test_gate` or `lesson_gate`.
- In a repo with its own `git lfs install --local`, that filter is off when a hook reads the repo.
- `staff-engineer` is shorter, with a fixed final report in 5 parts.
- `new-project` and `setup-repo` write `AGENTS.md`, and `CLAUDE.md` imports it. `.gemini/settings.json` points Gemini CLI at it. `new-project` asks about private data, and local or remote.
- On native Windows, a new project gets no `.claude/settings.json`. You do not delete it by hand any more.
- `repo_setup.py` notes a missing `AGENTS.md`, shows the last 30 lines of a failed commit check, and links ignored `node_modules` into its temporary worktree.
- The Python project template runs `uv run pytest -q` before each commit, with ruff v0.17.6.
- Evals: `run.sh` sets `EVAL_RUN=1` and uses `sonnet` as the judge.
- `writing-skills` 1.0.1: `technical-doc-standards` gets a "Completeness" section, and `fable-agent-patterns` names no model version. `hf-picks` 1.0.2.
- Shared rules: "graphify first" and "write a failing test first" are gone, fixed list sizes in the writing style are gone, and the subagent rule permits `second-opinion`.
- `scripts/ci-local.sh` runs all checks at the same time, reports every failure, keeps the log of a failed check, and says when the private-terms test was skipped. CI and `ci-local.sh` run the tests in parallel.

### Removed
- The loop engine: `loop-engineer`, `loop-audit`, `loop-approve`, the 3 loop agents, `loopctl.py`, `loop_gate.py`, `guard_loop`, the loop profiles and `docs/loop-engineering.md`.
- The skills `step-back` and `slop-audit`, and the hooks `churn_watch`, `coach_prompt`, `graphify_hint` and `guard_egm`.
- The optional plugin `addy-picks`.

What you do:

1. Update: `git pull`, then `./install.sh` (Windows: `.\install.cmd`).
2. If `addy-picks` is installed, the install asks about it. `y` uninstalls it. With no terminal the answer is No, and `--skip-plugin` skips the question.
3. Restart Claude Code. 6 old hook scripts stay empty for one release, so a session that is still open keeps working.
4. Optional: delete your own files that nothing reads now: `~/.config/claude/loop-profiles.local.json`, and each `.claude/loop-runs/` folder in your repos.

### Security
- Hooks run git with a safe config, so a repo config cannot make a hook run a command (file system monitor, Git hooks, filter and textconv drivers, signature program, submodule config, lazy fetch of a partial clone).
- If the list of these commands cannot be read, `test_gate` and `lesson_gate` run no git in that folder and do nothing.
- Shell hooks start Python isolated, so a `json.py` in the project folder is not loaded.
- A forced branch delete and a git command that skips the Git hooks (`--no-verify`, and `-n` for `commit` and `am`) ask, in each spelling that git accepts.
- `uv`, `uvx` or `pipx` that starts `hf` or `huggingface-cli` with a command on the ask list asks.
- `guard_compound` reads the command inside `cmd //c`, the Git Bash form.
- A command from the Bash tool that no guard can read is denied.
- Deny rules: read and edit of the cargo login files; edit of `~/.cargo/config.toml`, `~/.cargo/bin/` and `~/.rustup/`. The sandbox hides the login files and `CARGO_REGISTRY_TOKEN`.

### Fixed
- `scripts/import-bundle.sh` shows the output of git when the push fails.
- `test_gate` uses the repo's own `.venv` when it has pytest (Windows: `.venv\Scripts\python.exe`).
- In a plugin eval run, `notify` stays quiet.
- `test_gate` and `lesson_gate` no longer report a change when nothing changed. On a busy computer, two programs could write in another order and change the hash.

## [0.3.0] - 2026-11-23

### Added
- Loop engineering: `/safe-lean:loop-engineer`, `loop-audit` and `loop-approve`, the agents `loop-diagnoser`, `loop-log-reader` and `loop-reviewer`, and `loopctl.py`, `loop_gate.py`, `loop_hook.py`, `guard_loop.py`. macOS, Linux and WSL2; on native Windows the loop hooks do nothing.
- Skills: `staff-engineer`, `step-back`, `slop-audit`, `new-project`, `rdf-check`.
- Optional plugins: `writing-skills` (`ste-visual-first` moves here, plus `technical-doc-standards`, `winston-presentations`, `fable-agent-patterns`), `anthropic-skills` (Anthropic's `docx`, `pdf`, `pptx`, `xlsx`, `skill-creator`, Apache 2.0, unmodified), `addy-picks`, `ecc-picks`, `hf-picks`.
- Hooks that only advise: `coach_prompt`, `churn_watch`, `after_python_edit`, `graphify_hint`, `notify`. Opt-in: `test_gate`, `lesson_gate`, `guard_live_checkout`. `guard_egm` acts only when an EGM plugin is installed.
- `py.sh --advisory`: with no Python, an advisory hook exits 0; a guard still blocks.
- Packages: `packages/packages.json` with `brew`, `apt` and `winget` names; profiles `minimal`, `developer`, `full`, `work`. `install.py` asks for a profile and each group on every OS. `install.py pkg add|keep|list|brewfile|names`.
- `install.py --only STEP`, `--profile`, `--manager`, `--yes-packages`. New steps: `delta`, `shell`, `statusline`, `templates`, `macos`, `packages`.
- Shell config: zsh (a managed block in `~/.zshrc` and `~/.zprofile`), vim, starship, editorconfig, and a PowerShell profile for Windows. `git/config.delta`.
- Scripts: `backup-home.sh`, `macos-defaults.sh`, `make-bundle.sh`, `import-bundle.sh`, `skill-zip`, `install-jena` (`.sh` and `.ps1`), `bench-shell.sh`, `check-package-names.sh`, `ci-local.sh`.
- `claude/statusline.sh`, `claude/LESSON-STYLE.md`, and templates `CLAUDE.about-me.example.md`, `CLAUDE.profile.example.md`, `BENCHMARK-RECORD.md`.
- The project template gets `.claude/`, `.github/`, a pre-commit config, `src/`, `data/`, `notebooks/` and a smoke test.
- Deny rules: Claude's file tools do not edit `.git/config` or `.git/hooks/` (in the current project and below `~/git`). Ask rules: `gh pr checkout`, `gh repo sync`, `glab mr checkout`.
- A test fails on any private plugin name in the repo.
- `GUIDE.md` (with `docs/guide.html`, built by `docs/build.sh` with pandoc), `docs/SETUP.md`, `docs/decisions.md` (D1 to D24). `tests/test_docs.py` checks that each option, step, path, skill and link named in the docs exists.

### Changed
- `guard_secrets` uses one table of protected roots for file tools, shell words and globs. PowerShell writers (`Set-Content`, `Out-File`, `Add-Content`) count as writes.
- `guard_compound` uses one lexer and a table of checks, and reads `settings.sandbox.json` for excluded commands.
- `guard_main_branch` closes more push and history-write bypasses.
- `setup-repo` and `repo_setup.py` lock `.git` hooks and config of each repo (the `protect` step) and judge the default branch.

### Fixed
- `install.py --check` in a sandbox stopped with a traceback when it could not read a file. It now prints one line and exits 2. A tool folder it cannot read counts as "not found".

## [0.2.0] - 2026-11-16

### Added
- `install.sh` (macOS, Linux, Git Bash), `install.cmd` and `install.ps1` (Windows). They find a Python 3.9+, skip the Microsoft Store stub, and start `install.py`. With no Python, they ask, then install one with `winget`, `brew` or `apt-get`.
- `install.py` finds a tool that is installed but not on PATH (for example `~/.local/bin/claude`). On a yes, it adds the folder to PATH: a managed block in your shell file, or the Windows user PATH.
- `install.py` offers to install a missing tool (`git`, `claude`, Git Bash, `bubblewrap`, `socat`) with `winget`, `brew`, `apt-get` or the Claude Code installer. It asks first; `--check` only shows the command.
- `install.py --skip-tools`: only report the tools.
- `install.py` finds an old cached copy of the plugin (Claude Code keeps one per version) and, on a yes, runs `claude plugin update safe-lean@dotfiles-public`. Without it, a `git pull` alone keeps the old skills.
- The `setup-repo` skill, with `claude/repo_setup.py`, `claude/forge.sh` and `claude/templates/`. It makes a repo Claude-forward on branch `chore/claude-forward` and asks before push and PR. On Windows it writes no Bash allow rules.
- Ask rules: `claude plugin update`, GitLab writes (`glab mr create`, `glab api -X ...` and more), Hugging Face writes (`hf upload` and more), `forge.sh pr-create`, publishing an artifact, and the Gmail, Google Drive and Google Calendar connectors.
- Deny rules: `hf auth login` and the Hugging Face CLI install script.
- Sandbox: `glab` and the plugin's own `forge.sh` run outside it (they need the keychain), so they ask. A `forge.sh` from anywhere else stays in the sandbox. Hugging Face token files and `HUGGING_FACE_HUB_TOKEN` are hidden from sandboxed commands.

### Changed
- Auto mode is allowed: it is in the shift+tab cycle. Each session still starts in default mode, and bypass mode stays off.
- An older install left `permissions.disableAutoMode: "disable"`. `install.py` asks before it removes it.

### Fixed
- `claude/hooks/py.sh` passes the arguments after the script name. Before, a skill script got none.
- `install.sh` takes a `y` that ends in `\r` (Git Bash on Windows) as a yes.

## [0.1.0] - 2026-11-16

### Added
- The `safe-lean` plugin: guards for secrets, private terms, `pip install`, commits on `main` and compound commands, for the Bash and PowerShell tools and the file tools, on macOS, Linux and Windows.
- Safe settings (`settings.base.json`, `settings.sandbox.json`), shared rules (`claude/CLAUDE.md`), the writing style, git defaults, and `install.py`.
- Skills: `token-report` and `ste-visual-first`.
