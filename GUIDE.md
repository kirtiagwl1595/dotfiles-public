---
title: "Claude Code setup: user guide"
---

How to work with this setup after the install: where files go, how Claude Code finds its rules, what the guards block, which skills you have, and which habits save tokens.
For the install steps and the failure table, read the [README](README.md). For the design reasons, read [docs/decisions.md](docs/decisions.md). For setup notes and sandbox gotchas, read [docs/SETUP.md](docs/SETUP.md).

This guide has a web version, `docs/guide.html`. Rebuild it with `docs/build.sh` (needs `pandoc`; on Windows, run it in Git Bash).

Which OS: every command below works on macOS, Linux and Windows, unless a line says otherwise. Two things are not for native Windows: zsh (use the PowerShell profile there) and the sandbox. WSL2 has both: install Claude Code inside WSL2 to use them. On Windows, use PowerShell or Git Bash for the terminal commands.

# 1. Your folders

```
~ (home)             Windows: %USERPROFILE%
├── git/                       all your code (a suggestion, not a rule)
│   ├── dotfiles-public/       this repo (your clone)
│   ├── <project>/             one repo = one project = one .venv
│   └── _external/             other people's repos, read only
├── .claude/                   Claude Code, user level
│   ├── CLAUDE.md              your rules, plus the import lines from this repo
│   ├── settings.json          your settings, plus the safe values from this repo
│   └── plugins/               the safe-lean plugin and any optional plugin
└── .config/claude/            small switch files for opt-in hooks, your private-terms list
```

| Rule | Why |
|---|---|
| Keep code in one folder, for example `~/git/<project>` | One place to search and back up |
| One project = one git repo = one `.venv` | No clash between package versions |
| Keep your clone of this repo in place | `~/.claude/CLAUDE.md` imports files from it by path. If you move it, run the install again. |
| Never commit `.env` files, keys or raw data | `git/gitignore_global` blocks `.env`, `.venv/`, `CLAUDE.local.md` and `.claude/lessons/` in every repo |
| Notebooks explore, `src/` keeps | When notebook code works, move it to `src/` with a test |

# 2. Install, update, undo

| Task | macOS, Linux, Git Bash | Windows PowerShell or Command Prompt |
|---|---|---|
| See what would change | `./install.sh --check` | `.\install.cmd --check` |
| Install | `./install.sh` | `.\install.cmd` |
| Update after a `git pull` | `./install.sh`, then restart Claude Code | `.\install.cmd`, then restart Claude Code |
| Run one step | `./install.sh --only <step>` | `.\install.cmd --only <step>` |
| Run `install.py` yourself | `python3 install.py --check` | `py install.py --check` |

`install.py` asks before each change, saves a `<file>.bak` copy first, and never removes your own values. Running it again changes nothing that is done. The options:

| Option | Does |
|---|---|
| `--check` | Shows what would change. Changes nothing. |
| `--only STEP` | Runs one step. You can repeat it. |
| `--skip-plugin` | Does not run `claude plugin ...` |
| `--skip-tools` | Only reports the tools. Does not install them or change PATH. |
| `--profile NAME` | Package profile. Skips the menu. |
| `--manager brew\|apt\|winget` | Picks the package manager |
| `--yes-packages` | Answers yes to each package group |

The steps:

| Step | What it does | OS |
|---|---|---|
| `tools` | Checks `git`, `claude`, Git Bash and the sandbox tools; offers to install one | all |
| `rules` | Adds the import lines to `~/.claude/CLAUDE.md`; links the rules in `claude/rules/` to `~/.claude/rules/` (copies on Windows). It adds a missing file with no question, and asks before it replaces yours. | all |
| `settings` | Merges the safe settings into `~/.claude/settings.json` | all (the sandbox file: macOS and Linux) |
| `git` | Includes `git/config.shared` in `~/.gitconfig` | all |
| `plugin` | Installs or updates the `safe-lean` plugin; asks to uninstall the retired `addy-picks` plugin | all |
| `delta` | Offers `git/config.delta` (the `delta` git pager) | all |
| `shell` | A zsh block in `~/.zshrc` and `~/.zprofile`; vim, starship and editorconfig; on Windows, the PowerShell profile | zsh: macOS, Linux; profile: Windows |
| `statusline` | Offers `claude/statusline.sh` as your status line | all (needs `jq`) |
| `templates` | Offers the `CLAUDE.about-me.example.md` and `CLAUDE.profile.example.md` copies in `~/.claude` | all |
| `macos` | Runs `scripts/macos-defaults.sh` after a question | macOS only |
| `packages` | The package menu (section 4) | all |

Details and the undo steps: [README](README.md).

# 3. Where Claude Code reads its instructions

Claude Code reads all these files and joins them. They add up; they do not replace each other.

```
 Managed policy (IT, if any)   cannot be overridden
        │
 You, every project            ~/.claude/CLAUDE.md
        │                        ├── @<clone>/claude/CLAUDE.md        shared rules (from this repo)
        │                        ├── @<clone>/claude/CLAUDE.style.md  writing style (from this repo)
        │                        ├── @~/.claude/CLAUDE.about-me.md    optional: about you
        │                        └── @~/.claude/CLAUDE.profile.md     optional: about this computer
        │                        your own text goes below these lines
 This project, the team        <project>/CLAUDE.md      in git
        │
 This project, only you        <project>/CLAUDE.local.md   not in git
        │
 A sub-folder                  <project>/src/api/CLAUDE.md   loads when Claude works there
```

The two optional files come from the templates `claude/CLAUDE.about-me.example.md` and `claude/CLAUDE.profile.example.md`. The `templates` step copies each one to `~/.claude`. Fill in the `<placeholder>` values, then add the `@` import line to `~/.claude/CLAUDE.md`. The step never replaces a file you have.

| You want Claude to know | Put it in |
|---|---|
| A rule for every project on your machine | Your own text in `~/.claude/CLAUDE.md`, below the import lines |
| Something about you | `~/.claude/CLAUDE.about-me.md` |
| Something about this computer (OS, shell, package manager) | `~/.claude/CLAUDE.profile.md` |
| How to run, test and lint one project | That project's `CLAUDE.md` |
| A private note for one project, or your rules for a team repo | That project's `CLAUDE.local.md` (the global gitignore keeps it out of git) |
| A rule for one folder | `src/api/CLAUDE.md`, or `.claude/rules/api.md` with a `paths:` line |
| Lessons that Claude writes for you | `.claude/lessons/` in the repo (never in git) |

Commands and tips:

- `/init` writes a first `CLAUDE.md` for a project by reading the code. Edit it after.
- `/memory` shows which files are loaded and opens them. It also turns auto memory on or off.
- A line `@path/to/file` inside a CLAUDE.md imports that file.
- Keep each CLAUDE.md under about 200 lines. Short and specific rules work best.
- Settings stack the same way: `~/.claude/settings.json` (you), `.claude/settings.json` (project, in git), `.claude/settings.local.json` (project, only you).
- Instructions are advice. A guard (section 6) blocks what must never happen.

# 4. Packages and shell

## Packages

`packages/packages.json` is one list of tools. Each package has a `brew`, an `apt` and a `winget` name, or a note when an OS has none.

| Profile | Groups | brew | apt | winget |
|---|---|---|---|---|
| `minimal` | essentials | 5 | 3 | 5 |
| `developer` | + core-cli, shell, dev-checks, data-utils, fonts | 30 | 19 | 25 |
| `full` | + utilities, rust, apps | 46 | 25 | 35 |
| `work` | `developer` + work-extras | 31 | 19 | 26 |

1. Run `./install.sh --only packages` (Windows: `.\install.cmd --only packages`).
2. Pick a profile by number. `0` skips.
3. Answer `y` or `N` for each group. Nothing installs before your `y`.

Run `python3 install.py --only packages --check` (Windows: `py install.py --only packages --check`) to see the plan only.

| Command | Does |
|---|---|
| `python3 install.py pkg add <name>` | Installs one package and records it as a trial |
| `python3 install.py pkg keep <name>` | Moves a trial into your own list |
| `python3 install.py pkg list` | Shows trials and kept packages |
| `python3 install.py pkg brewfile <profile>` | Prints a Brewfile for `brew bundle` |
| `python3 install.py pkg names` | Prints the names of one manager, for scripts |

Your trial list and your own list (`packages/trials.json`, `packages/local.json`) stay out of git. On Windows, use `py install.py pkg ...`. Some `apt` and `winget` names are not checked on a real machine: `scripts/check-package-names.sh brew|apt|winget` reports a name that the manager does not know (macOS, Linux, Git Bash).

## Shell: macOS and Linux (zsh)

The `shell` step adds a block `# >>> dotfiles-public zsh >>>` to `~/.zshrc` and `~/.zprofile`. The block loads `shell/zsh/` from your clone. Your own lines stay. Every tool is optional: a missing tool skips its lines. Put your own extra lines in `~/.zshrc.local`.

| Type | Does |
|---|---|
| `z <part of a folder name>` | Jumps to a folder that you used before (zoxide) |
| Ctrl+R, Ctrl+T | Fuzzy search of your history and of files (fzf) |
| `ll`, `la`, `lt` | Better `ls`: list, with hidden files, as a tree (eza) |
| `cat` | `bat`: colours and line numbers |
| `lg` | `lazygit`, git in a terminal UI |
| `gs` | `git status -sb` |
| `py`, `act`, `venv` | `uv run python`, activate `.venv`, make a `.venv` |
| `newproj <dir>` | A new uv project with a Jupyter kernel and the project files of `claude/scaffold.py`. For private data, add `--private`. For a project that calls an LLM, add `--evals`. |
| `cw <task>` | Claude in its own git worktree and branch (parallel agents) |
| `pkgadd`, `pkgkeep`, `pkgtrials` | Shortcuts for `install.py pkg add`, `keep` and `list` |
| `brewup`, `update_all` | Update Homebrew; update the OS, Homebrew and uv tools |
| `mkcd <folder>`, `extract <file>` | Make a folder and enter it; unpack any archive |

`scripts/bench-shell.sh` times your login shell (`zsh -il -c exit`) and prints the median.

## Shell: Windows (PowerShell)

The `shell` step copies `shell/powershell/Microsoft.PowerShell_profile.ps1` to the path that PowerShell reports in `$PROFILE`. It has the same ideas as the zsh block: `..`, `mkcd`, `gs`, `py`, `act`, `venv`, Up and Down history search, listing aliases, and `z` and the starship prompt when those tools exist. Put your own lines in `$HOME\.profile.local.ps1`.

## Git defaults

`git/config.shared` gives you: first branch `main`, rebase on pull, prune on fetch, a first `git push` that sets the upstream, and the aliases `git st` (short status), `git lg` (graph of the last 20 commits), `git last` (last commit with files) and `git unstage <file>` (undo `git add`). It sets no name, email or signing key. The `delta` step adds `git/config.delta` (colours and line numbers in diffs).

# 5. Start a project

Ask Claude: "start a new project called churn-model" (the `new-project` skill). It makes the folder, the uv project and `.venv`, a Jupyter kernel, the project files, the tests and the first commit. It asks if the project handles private data, and if it is local or remote. It asks before it creates a private repo on GitHub or GitLab. Python is the default. For Rust or another language, say so (see "Rust" below).

By hand, the same on all three OS:

1. `mkdir ~/git/churn-model`, then `cd ~/git/churn-model`, then `git init`. (This works in bash, zsh and PowerShell.)
2. `uv init`, then `uv add pandas`. `uv` makes the `.venv`. In zsh, `newproj ~/git/churn-model` does steps 1 and 2, adds a Jupyter kernel and writes the project files.
3. `claude`, then type `/setup-repo`.

Install `uv` if you have none: it is in the `essentials` group of the packages for `brew` and `winget` (macOS `brew install uv`, Windows `winget install --id astral-sh.uv -e`). On Linux, use `brew` or the installer on the uv documentation page: `apt` has no `uv`.

A new Python project gets these files (`claude/templates/common/` and `claude/templates/project/`):

```
<project>/
├── AGENTS.md                 project rules for every AI coding tool
├── CLAUDE.md                 imports AGENTS.md; Claude-only lines go here
├── ARCHITECTURE.md           what the parts are and how they connect
├── .gemini/settings.json     tells Gemini CLI to read AGENTS.md
├── .claude/settings.json     project permissions (not on native Windows)
├── README.md
├── .github/                  pull request template
├── .pre-commit-config.yaml   ruff, key checks, gitleaks and pytest before each commit; the local CI before each push
├── .gitattributes            shell scripts keep LF line ends, also on Windows
├── scripts/ci-local.sh       the local CI: all checks at the same time
├── pyproject.toml, uv.lock   packages (uv add ...)
├── src/                      code that is kept
├── tests/                    pytest: a smoke test and a doc test
├── evals/                    golden examples, only with --evals (section 12)
├── notebooks/                Jupyter
├── data/raw/                 input data (never committed)
└── docs/                     doc rules, design.md, decisions.md, backlog.md
```

## One rules file for every AI tool

`AGENTS.md` holds the rules of a project. It is an [open standard](https://agents.md) that many AI coding tools read. `CLAUDE.md` imports it with `@AGENTS.md`. For a tool that does not read it, say "read `AGENTS.md` first".

> Warning: the Claude guards do not run in other tools. There, nothing blocks a read of a secret file. The tests and the commit checks still run.

To add the project files without Claude, run this from the root of your clone:

```
bash claude/hooks/py.sh ../scaffold.py <python|rust|other> <dir>
```

It never overwrites a file that has content. It marks a new file with `+` and a kept file with `=`. The options:

| Option | Does |
|---|---|
| `--private` | For private data: adds a threat model, a folder for synthetic fixtures and a commit check that rejects data files |
| `--evals` | Python only, for a project that calls an LLM: adds golden examples in `evals/` |
| `--only <file>` | Adds one file of the standard, for example `docs/backlog.md`. When the repo has that doc under another name, it adds nothing and prints the `git mv` command. |
| `--existing` | For a repo that has code: adds only the docs, the commit checks and the doc test |
| `--ci` | Adds only the local CI (next section). It also takes the kind `node`. |
| `--check` | Prints the report and writes nothing |

On native Windows it writes no `.claude/settings.json`: there is no sandbox, so its allow rules would run commands with no question.

The commit checks start after `uvx pre-commit install`. They need `gitleaks` on PATH: it is in the `dev-checks` package group (section 4).

## The local CI of a project

`scripts/ci-local.sh` runs the lint, the type check, the tests and the build of a project at the same time, on your computer. The `ci-local` hook starts it before each `git push`, and a check that fails stops the push. A new project has it. For a project that exists, use `/setup-repo`, or run this from the root of your clone:

```
bash claude/hooks/py.sh ../scaffold.py <python|rust|node|other> <dir> --ci
```

| Task | How |
|---|---|
| Turn it on, once for each clone | `uvx pre-commit install --allow-missing-config` |
| Run it with no push | `bash scripts/ci-local.sh` |
| Add or remove a check | Change the list `CHECKS` at the top of the script. While the list is empty, each push stops. |
| Skip it one time | `git push --no-verify` |
| Run it on a Git server too | Add `--server github` or `--server gitlab` to the command above. The job calls the same script. |
| Use it in a team repo | Add `--team`. It writes only `.claude/ci-local.sh`, which Git ignores. No hook runs it. |

- The Python list needs `uv.lock` and the packages `ruff`, `pytest` and `pytest-xdist`. The command names what is missing.
- On Windows, the script runs in the Bash that Git for Windows brings.
- The GitLab file has not run on a GitLab server yet. Check it with `glab ci lint` before you trust it.

## Rust

Rust is an option for a new project. Python stays the default. Ask for it, for example "start a new Rust project called log-filter". You need `cargo` (install it with `rustup`). On Windows you also need the Visual Studio C++ Build Tools.

The sandbox does not open crates.io or the cargo caches. A command that downloads crates runs outside the sandbox, so Claude asks you first. `cargo install`, `cargo publish` and `cargo login` also ask.

The Rust rules are in `claude/rules/rust.md`. The `rules` step links them to `~/.claude/rules/` (a copy on Windows). Claude loads them only when it reads or edits a `.rs` or `Cargo.toml` file. The `rust` package group (`rustup`, `cargo-audit`) is in the `full` profile (section 4). After `rustup` is installed, run `rustup default stable`.

The Rust files come from `claude/templates/rust-project/` (`AGENTS.md`, `.pre-commit-config.yaml`, `src/main.rs`) and `claude/templates/common/`. Then `cargo init --bin` makes the crate around them. `/setup-repo` offers a Python repo an opt-in Rust section for its `AGENTS.md`, and writes it only on your yes.

The daily loop:

```
git switch -c feature/clean-data     1. branch (never work on main)
uv add pandas                        2. packages: uv add, never pip install
uv run pytest -q                     3. test
git commit -am "Clean the data"      4. commit
git push -u origin HEAD              5. push (Claude asks you first)
                                     6. open the PR (GitHub) or MR (GitLab)
```

`gh pr create` opens a PR on GitHub. `glab mr create` opens an MR on GitLab. The `setup-repo` skill uses `claude/forge.sh pr-create`, which picks `gh` or `glab` from the `origin` remote.

# 6. What the guards do for you

These guards run on every OS. They start through `claude/hooks/py.sh`, which finds a working Python 3.9 or later. Without one, a guard blocks the tool call; it never fails open.

| When Claude... | Guard | Result |
|---|---|---|
| runs any Bash or PowerShell command | `guard_bash` | Runs the Bash checks below in one process |
| runs `pip install` | `guard_pip` | Blocked. Says "use `uv add`". |
| commits, pushes or merges on `main`, or moves `main` from another branch | `guard_main_branch` | Blocked. Says "make a branch". Also blocked when a loop or a variable hides which repo the command changes: Claude then writes the path in plain words. |
| reads or writes SSH keys, cloud or git credentials, keychains, `.env` files or `~/Documents` | `guard_secrets` | Blocked |
| chains commands (`a && b`, `$(...)`, `bash -c`) | `guard_compound` | Checks each part against the ask and deny rules. Denies `env -S "<command>"`, which hides a command in a text. Denies a command from the Bash tool that it cannot parse (asks for PowerShell). Asks for a forced branch delete and for a git command that skips the Git hooks. Denies a `gh` or `glab` filter that reads the environment, because it could print a token. Outside the sandbox, denies a chain of steps that are not all allowed. |
| writes a term from your own list into lessons, Claude memory or a `dotfiles` repo | `guard_private_terms` | Blocked. The list is `~/.config/claude/private-terms.txt`, one term per line. No file: no effect. |

Opt out of the main-branch guard for one repo: `git config claude.allowMain true`. Run it in your own terminal: `guard_compound` blocks it for Claude.

## Keep `main` in place in Git itself

The guard reads the command that Claude types. It cannot see a `git` call inside a script, an alias or a function. The install step `protect-main` adds a Git hook for that. It needs Git 2.54 or later, and it asks first.

| OS | Command, from the root of your clone |
|---|---|
| macOS, Linux | `python3 install.py --only protect-main` |
| Windows | `py install.py --only protect-main` |

- It stops a change, a delete or a rename of `main` and `master`, and a push to a `main` that exists on the server. It checks only commands that start inside Claude Code, also the ones that you type there with `!`. Your own terminal is free.
- It allows the first commit of a repo, a clone, a move to a commit that `origin` already has (`git pull`), and a repo in a temp folder.
- After a stop, `main` did not move, but files can be staged.
- It stops mistakes, not a program that wants to get past it: `git push --no-verify` or `env -i` does.
- After you move your clone, run the full install again.

To switch it off, remove the `[include]` of `protect-main.gitconfig` from `~/.gitconfig`.

The deny rules also stop Claude's file tools from editing `.git/config` and `.git/hooks/`, in the current project and in every repo below `~/git`. A Git hook runs code on each commit, so this keeps Claude from planting one. `/setup-repo` writes the same rule for a repo in another folder (section 9).

What each guard matches in detail: [README](README.md), section "What each guard blocks".

## The deny log

Each block, deny or ask of a guard adds one line to a local log: the date, the hook, the guard, the kind, the session id and a short check name. The log never holds a path, a command or the reason text.

At the start of a session, at most once in 7 days, you see a report of the last 7 days: denies, repeat tries, which check asked how often, and how many prompts a guard caused. Claude does not get this text.

The log is `deny-log.tsv` in `~/.claude/plugins/data/safe-lean-dotfiles-public/` (Windows: `%USERPROFILE%\.claude\plugins\data\safe-lean-dotfiles-public\`). The file `deny-report-last` next to it holds the time of the last weekly report: delete it to see the report at the next start. An eval run writes nothing.

To print the report yourself:

| OS | Command, from the root of your clone |
|---|---|
| macOS, Linux | `python3 claude/hooks/_deny_log.py report` |
| Windows | `py -3 claude\hooks\_deny_log.py report` |

The report covers the last 30 days. `--days N` changes that, and `--log FILE` reads another log file.

## Permission modes

| Where the command runs | What happens |
|---|---|
| macOS, Linux: inside the sandbox | Runs with no question |
| macOS, Linux: outside the sandbox | Claude asks you |
| Windows, default mode | Claude asks you for every command (no sandbox) |
| Any OS: a command that matches an ask rule (`git push`, `rm`, `gh pr create`, `winget install`) | Claude asks you |
| Any OS: a command that a guard or a deny rule blocks | Claude cannot run it |

Press Shift+Tab to change the mode: default, accept edits, plan mode and auto mode. Bypass mode is off. Each session starts in default mode.

In auto mode, a classifier decides instead of you. Deny rules and guards still apply. On Windows, nothing else stands between Claude and the shell: use auto mode with care.

# 7. Hooks that advise or that you switch on

The advisory hooks start with `py.sh --advisory`: with no Python they do nothing, so they never block your prompts.

| Hook | What it does | On by default |
|---|---|---|
| `after_python_edit` | Runs `ruff format` and `ruff check` on an edited `.py` file, when `ruff` is installed | yes |
| `notify` | A desktop note when Claude finishes or waits (macOS, Linux `notify-send`, Windows toast) | yes |
| `_deny_log` | At session start, shows you the guard report (section 6), at most once in 7 days | yes |
| `log_prompts` | Counts the prompts that a guard caused, for the deny log. It never decides. | yes |
| `test_gate` | Runs the repo's tests when Claude says it is done and `.py` files changed. It uses the repo's `.venv` when that has pytest, else `uv`. It runs outside the sandbox. | no: create `~/.config/claude/test-gate` |
| `lesson_gate` | Asks once for a lesson file in `.claude/lessons/` after real work, also in a worktree that the session made and left | no: create `~/.config/claude/lesson-gate` |
| `guard_live_checkout` | Blocks edits and file-changing git in a clone that you name as "live" | no: list the folder in `~/.config/claude/live-checkout.txt` |

A change inside a submodule does not start `test_gate` or `lesson_gate`.

An empty file is enough for `test-gate` and `lesson-gate`. To turn one off, delete the file. Windows: the folder is `%USERPROFILE%\.config\claude`.

`guard_live_checkout` is for a clone that you use as the live copy of your config. Claude then works in a worktree of that clone (`.claude/worktrees/`), and you deploy by merge and pull.

# 8. Skills and plugins

## Skills in `safe-lean`

| Skill | What it does |
|---|---|
| `/setup-repo` | Makes the current repo ready for Claude and other AI tools (`AGENTS.md`, `CLAUDE.md`) on branch `chore/claude-forward`. Checks the docs, the folder rules and the action versions (section 9). Asks before push and PR. A team repo gets only local, ignored files, unless you type `--shared`. |
| `/new-project` | A new Python or Rust project (section 5) |
| `/token-report` | Your Claude Code token use and cost: today, the last 7 days, and each session |
| `/staff-engineer` | For a feature or a multi-file change: read first, two options, the tests, the failure modes, then code |
| `/plan-rules` | The parts of each plan (recommendation, "Done when", to-do list), and what Claude does when the work needs something that the plan does not have. The shared rules tell Claude to load it for each plan. |
| `/rdf-check` | Validates RDF files and runs SPARQL with Apache Jena. Install Jena: `scripts/install-jena.sh` (Windows: `scripts/install-jena.ps1`). |

The full names have the plugin first: `/safe-lean:setup-repo`, `/safe-lean:new-project` and so on. Type `/` to see all skills. Say the task in your own words, and Claude loads the matching skill.

## A second opinion

The agent `safe-lean:second-opinion` gives a read-only review of one plan, decision, claim, risky change or repeated failure. It runs on Opus at high effort, so it uses more of your plan than a small agent.

The shared rules tell Claude to start it:

- before you approve a plan (each plan, also a docs-only plan),
- when the same failure returns after 2 fixes,
- before a decision that is hard to undo.

The agent's description also names a claim that no test can check, and a risky change in unfamiliar code. Claude checks each finding against the text before it acts. To start it yourself, type "get a second opinion on this plan".

## After you approve a plan

The shared rules tell Claude to make a git worktree (the `EnterWorktree` tool) and a feature branch before the first edit. So your checkout shows no change while Claude works: look in `.claude/worktrees/<name>`. The first reply after your yes names the worktree and the branch. Your changes that are not committed are not in the worktree.

## Optional plugins

Each plugin adds its skill descriptions to every session, so install only what you use. Install one with `claude plugin install <name>@dotfiles-public`.

| Plugin | Skills | Notes |
|---|---|---|
| `writing-skills` | `ste-visual-first`, `technical-doc-standards`, `winston-presentations`, `fable-agent-patterns` | This repo's own writing skills |
| `anthropic-skills` | `docx`, `pdf`, `pptx`, `xlsx`, `skill-creator` | By Anthropic, unmodified, Apache 2.0. For Claude Code users who do not get these skills from claude.ai. |
| `ecc-picks` | `eval-harness` | Helps design bigger eval suites. MIT. |
| `hf-picks` | `hf-cli` | The Hugging Face `hf` command. Leave it disabled until you need it. Apache 2.0. |
| `ui-picks` | `unslop-ui` | Finds filler copy, decoration and chart clutter on a web screen. Shows a change list and waits for your yes. MIT. |

For the Hugging Face skill: do not use `hf auth login`, because it saves the token as plain text, and the deny rules block it. Keep the token in your OS keychain or password manager, and run commands that need it yourself, in your own terminal. Commands that publish or cost money ask first.

# 9. Set up one repo or many

`/setup-repo` runs `claude/repo_setup.py`. You can run it yourself through the same launcher the guards use. The launcher finds a working Python on every OS. Run these from the root of your clone:

| Command | Does |
|---|---|
| `bash claude/hooks/py.sh ../repo_setup.py plan <repo-or-folder>` | Report only. Changes nothing. |
| `bash claude/hooks/py.sh ../repo_setup.py apply <repo-or-folder>` | Makes the changes and commits them on `chore/claude-forward`. Never pushes. |
| `bash claude/hooks/py.sh ../repo_setup.py apply <repo-or-folder> --untrack` | Also runs `git rm --cached` on tracked personal or secret files. The files stay on disk. |
| `bash claude/hooks/py.sh ../repo_setup.py team <repo>` | Prints the team owner (exit 0) for a team repo, nothing (exit 1) for your own repo |
| `bash claude/hooks/py.sh ../repo_setup.py docs <repo> [--ref=<branch>]` | One line for each doc of the project standard: `✓` is in order, `!` needs a fix. Changes nothing. |
| `bash claude/hooks/py.sh ../repo_setup.py layout <repo> [--ref=<branch>]` | Checks the folder rules: `!` is a fault, `~` a hint, `=` a fault that you accepted. Changes nothing. |
| `bash claude/hooks/py.sh ../repo_setup.py ci <repo> [--ref=<branch>]` | Checks the local CI: the script, its hook, and if this clone has the hook. Changes nothing. |
| `bash claude/hooks/py.sh ../check_actions.py <repo>` | Checks that each action version in the GitHub workflows exists. Exit 1: one does not. Needs github.com, no login. |
| `bash claude/hooks/py.sh ../repo_setup.py protect <repo>` | Locks `.git/hooks` and `.git/config` for Claude in a repo outside `~/git`, in the ignored `.claude/settings.local.json` of the main checkout. No commit. |

On Windows, run these in Git Bash. A folder of repos works too: it sets up each repo under it.

- The setup is judged and built from the default branch (`origin/HEAD`, else `main` or `master`), whatever is checked out. Your checkout is never switched.
- A repo with uncommitted work is skipped.
- A setup branch with an older setup, or built on other work, shows as stale. Do not merge a stale branch as setup. The tool never deletes or rewrites it.
- It never pushes.
- It names the docs that a repo lacks, and its layout faults. Run `/setup-repo` there: it offers each fix.
- When a commit check fails, it shows the last 30 lines of the output.
- `docs`, `layout` and `ci` read commits: the default branch and the setup branch, or the one in `--ref`. So commit first.
- `team`, `docs`, `layout` and `ci` need your login on the Git server. In the sandbox it can be unknown (exit 2): run the command outside the sandbox, or set `FORGE_GIT_USER` to your user name there.
- Python repos get the allow rules for `uv` and `ruff`. A repo of another language with a few Python helper files does not.

## A repo that is not yours to set up

List it in `~/.config/claude/not-mine.txt` (Windows: `%USERPROFILE%\.config\claude\not-mine.txt`): one full path in each line, `~` is allowed, and `#` starts a comment. A run over a folder of repos then makes no branch and no commit there. It still warns about tracked secret files and still locks `.git/hooks` and `.git/config`. A run for that one repo ignores the list. When the list cannot be read, the run commits nothing in any repo.

## Folder rules

`claude/LAYOUT-RULES.md` has 5 rules for the folders of a project. The short form:

```
<project>/
├── AGENTS.md            the entry file, at most 60 lines
├── docs/                what is true now, the decisions, the backlog
├── evals/               a folder with a repeated run
│   ├── CONTEXT.md       its inputs, steps, outputs and check
│   ├── cases.jsonl      input: the same for each run
│   └── output/          what a run writes
└── docs/map/            optional: what else changes with a part
```

`/setup-repo` proposes a move only for a real fault, shows a table of the old and new paths, and waits for your yes. In a team repo it changes no shared file, unless you type `/setup-repo --shared` for that repo.

The rules come from ICM, a method for workflows of AI agents. Its authors have no controlled test on code repos, so the map is optional (decision D47).

## GitHub and GitLab: `forge.sh`

`forge.sh` is one helper for GitHub and GitLab: `bash claude/forge.sh kind`, `auth-check`, `whoami` and `pr-create`. It reads the host from the `origin` URL, never targets `upstream`, and needs no Python. Add `--dry-run` as the first argument to print the command instead of running it.

# 10. The status line

The `statusline` step offers `claude/statusline.sh` as your status line. It shows `model · ctx 34% · branch ✘2 · $0.42 · cache 91%`: the model, the context used, the branch and the count of uncommitted files, the session cost and the prompt-cache hits. It needs `jq`; without it, it prints only `Claude`. It works in Git Bash on Windows.

# 11. Save tokens

Quality first: pick a strong model for hard work. Cut only waste.

| Habit | Why |
|---|---|
| `/clear` between unrelated tasks | Old context goes with every message |
| `/compact focus on X` when the context is large | Keeps what matters, drops the rest |
| `/context`, `/usage`, `/cost` | See where tokens go |
| Specific prompts ("add a test for `load_sales` in `src/io.py`") | A vague prompt makes Claude read many files |
| Plan mode for big work; Esc early and `/rewind` when it goes wrong | No expensive wrong turns |
| `graphify query "..."` before broad reading, in a repo that has `graphify-out/` | The graph answers without opening files |
| Quiet pytest (`-q --tb=short`, which `/setup-repo` sets for uv projects) | Test logs are big |
| `/token-report` each week | Today, the week, each session |

`graphify` is an optional third-party tool. This repo does not install it. The setup sets the subagent model to `sonnet` (`CLAUDE_CODE_SUBAGENT_MODEL` in `claude/settings.base.json`); your own `~/.claude/settings.json` wins if you set another.

# 12. Secrets and evals

## Secrets

Keep keys out of `.env` files in git and out of chat. The guards block Claude from the places where an OS keeps secrets:

| OS | Where keys can live | Claude cannot run |
|---|---|---|
| macOS | Keychain | `security find-generic-password -w` |
| Linux | A keyring | `secret-tool lookup` |
| Windows | Credential Manager | `cmdkey`, `vaultcmd`, `Get-StoredCredential` |

1. Store a key with your OS tool or a password manager, in your own terminal.
2. Export the key in your own terminal, for example `export ANTHROPIC_API_KEY=...` (PowerShell: `$env:ANTHROPIC_API_KEY = "..."`). Then run the command that needs it.
3. If Claude needs to know which variables exist, give it only the names.

In the sandbox (macOS, Linux), the variables `GH_TOKEN`, `GITHUB_TOKEN`, `GITLAB_TOKEN`, `ANTHROPIC_API_KEY`, the AWS keys, `CARGO_REGISTRY_TOKEN` and `HF_TOKEN` are hidden from every command.

## Evals: advice, enforce, measure

```
 CLAUDE.md and skills  = advice    (Claude should ...)
 guards and deny rules = enforce   (Claude cannot ...)
 evals                 = measure   (does it work, and does the plugin help?)
```

| Evals for | Where | Run |
|---|---|---|
| This plugin (does a skill fire on normal words? no skill for a plain question? tests before a commit? team repos stay local?) | `claude/evals/` | `claude/evals/run.sh` (macOS, Linux, WSL2). It costs model calls on your plan; try `claude/evals/run.sh --case no-skill-for-questions --runs 1 --ablation none` first. |
| Your projects (is the output still right?) | `evals/cases.jsonl` in each new project | `uv run pytest -m eval` |

Plain `pytest` skips project evals, so they never spend tokens by accident. Each line of `cases.jsonl` holds `input` and `expected`, or a `criteria` line for an LLM judge (needs `uv add --dev anthropic` and `ANTHROPIC_API_KEY` in your environment).

# 13. Scripts

All scripts are in `scripts/`. Run them from the root of your clone.

| Script | Does | OS |
|---|---|---|
| `scripts/make-bundle.sh` | Packs the repo into one file to carry to another computer | macOS, Linux, Git Bash |
| `scripts/import-bundle.sh` | Applies such a bundle (fast-forward `main`). It asks first and never merges or resets. | macOS, Linux, Git Bash |
| `scripts/backup-home.sh <folder>` | An encrypted archive of your home folder, with `age`, before big changes | macOS, Linux |
| `scripts/macos-defaults.sh` | User-level macOS settings. It saves the old values first. `install.py --only macos` runs it. | macOS only |
| `scripts/install-jena.sh`, `scripts/install-jena.ps1` | Apache Jena for `/rdf-check` | macOS, Linux; Windows |
| `scripts/skill-zip.sh <skill>` | Packs one skill into a zip to upload to claude.ai | all (Python) |
| `scripts/check-package-names.sh <manager>` | Reports package names that a manager does not know | macOS, Linux, Git Bash |
| `scripts/bench-shell.sh` | Times your login zsh | macOS, Linux |
| `scripts/ci-local.sh` | Runs the checks of the CI workflow on your computer, all at the same time, before you push. It prints the output of each check that fails. | macOS, Linux, Git Bash |
| `scripts/check-private.py` | Looks for your private terms, name, email and home path in each commit that `origin/main` does not have, also in its author and committer. `--text <file>` reads the text of a PR too. Exit 2 means that the check did not run. | all (Python) |

# 14. Run the tests of this repo

| Task | Command |
|---|---|
| Tests | `uv run --no-project --with pytest --with pytest-xdist --with pre-commit pytest -q -n auto --dist worksteal tests` |
| Lint and format check | `uvx ruff@0.17.2 check .` and `uvx ruff@0.17.2 format --check .` |
| Both, as CI does | `scripts/ci-local.sh` |

If `scripts/ci-local.sh` says that there is no readable private terms file, that run did not check for private terms. Run `python3 scripts/check-private.py` outside the sandbox before a push: it also reads the older commits of your branch.

Change a guard: write a test first, run the tests, raise `version` in `claude/.claude-plugin/plugin.json`, add a dated section to `CHANGELOG.md`, commit, then run `claude plugin update safe-lean@dotfiles-public`. Claude Code copies a plugin once for each version: without a version change, the old guards keep running.

# 15. More

- Install steps, failure table and undo: [README](README.md)
- Setup notes and sandbox gotchas: [docs/SETUP.md](docs/SETUP.md)
- Design decisions: [docs/decisions.md](docs/decisions.md)
- What changed in each version: [CHANGELOG.md](CHANGELOG.md)
- Claude Code docs: <https://code.claude.com/docs>
