# Setup notes: how it works and what to know

Start with the [README](../README.md) for what this repo does and how to install it. The [user guide](../GUIDE.md) covers daily work. This file explains each piece, and lists the sandbox and settings facts that can surprise you.

## 1. What is in the repo

```
 install.sh / install.cmd / install.ps1   find a Python 3.9+, start install.py
 install.py                               the installer (--check first, --only STEP, pkg ...)
 packages/                                packages.json (one list for brew, apt, winget), pkgs.py
 shell/                                   zsh block, PowerShell profile, vim, starship, editorconfig
 git/                                     config.shared, config.delta, gitignore_global, protect-main.sh
 scripts/                                 bundle, backup, macOS defaults, Jena, skill zip, checks
 docs/                                    README.md (the map of the docs), this file, decisions, backlog, the guide page
 claude/                                  Claude Code
 ├── CLAUDE.md, CLAUDE.style.md           shared rules and writing style, imported by ~/.claude/CLAUDE.md
 ├── rules/                               path-scoped rules (rust.md), linked to ~/.claude/rules/
 ├── CLAUDE.*.example.md                  templates for your own about-me and computer files
 ├── settings.base.json                   merged into ~/.claude/settings.json (all OS)
 ├── settings.sandbox.json                merged too, on macOS and Linux only
 ├── merge_settings.py                    the merge: your values stay
 ├── repo_setup.py, forge.sh              helpers of the setup-repo skill
 ├── setup_docs.py, setup_layout.py       the checks behind `repo_setup.py docs` and `layout`
 ├── setup_ci.py                          the local CI of a project: its files, and the check behind `repo_setup.py ci`
 ├── check_actions.py                     checks that the action versions of a repo exist
 ├── LAYOUT-RULES.md                      the folder rules for every project
 ├── scaffold.py                          copies the project templates, never overwrites a file
 ├── statusline.sh                        the status line
 ├── .claude-plugin/                      makes this folder a plugin (safe-lean) and a marketplace
 ├── hooks/                               guards and advisory hooks, started by py.sh
 ├── skills/, agents/                     the safe-lean skills and the second-opinion agent
 ├── plugins/                             optional plugins (section 6)
 ├── evals/                               skill trigger evals (run.sh)
 └── templates/                           project files that scaffold.py and the skills copy
 tests/                                   pytest for the installer, the hooks, the helpers and these docs
```

## 2. The building blocks

| Concept | What it is | Where here |
|---|---|---|
| CLAUDE.md | Instructions that Claude reads at the start of each session | `claude/CLAUDE.md`, `claude/templates/common/CLAUDE.md` |
| AGENTS.md | Project rules for every AI coding tool. `CLAUDE.md` imports it. | `claude/templates/` |
| settings.json | Permissions (allow, ask, deny), environment variables, sandbox | `claude/settings.base.json`, `claude/settings.sandbox.json` |
| Permission mode | How much Claude asks before it acts. Switch with Shift+Tab. | Default mode at start; bypass mode off |
| Hooks | Commands that Claude Code runs at fixed events. Exit code 2 blocks the call and sends the message to Claude. | `claude/hooks/hooks.json` |
| Skills | A folder with `SKILL.md`. Claude loads it when the task matches, or you type `/<name>`. | `claude/skills/` |
| Plugin | A bundle of hooks, skills and agents, installed from a marketplace | `claude/.claude-plugin/` |

## 3. The hooks

Guards block. They fail closed: input a guard cannot parse is blocked (exit 2), and an error inside a check gives a deny. They start through `claude/hooks/py.sh`, which exits 2 when it finds no Python 3.9 or later.

| Guard | Event | What it does |
|---|---|---|
| `guard_secrets.py` | PreToolUse, file tools and Bash | Blocks private folders and files (SSH, cloud and git credentials, keychains, `.env` files, `~/Documents`) from one table of roots, for file tools, shell words and globs. A PowerShell write (`Set-Content`, `Out-File`, `Add-Content`) counts as a write. |
| `guard_bash.py` | PreToolUse, Bash and PowerShell | Runs the Bash guards below, and the Bash form of `guard_private_terms`, in one Python process. The strongest result wins: block, deny, ask. |
| `guard_pip.py` | through `guard_bash` | Blocks `pip install`, also `python -m pip` and `py -m pip` |
| `guard_main_branch.py` | through `guard_bash` | Blocks history writes on `main` or `master`, in every folder that a loop, a block or a subshell can name. When it cannot know the folder, it blocks and asks for the path in plain words (D44). From any branch, it blocks a command that moves or deletes `main` (D45). Opt out per repo, in your own terminal: `git config claude.allowMain true`. |
| `guard_compound.py` | through `guard_bash` | One lexer and a table of checks. Splits a compound command and checks each part against the ask and deny rules. Denies a download piped into a shell. Denies `env -S "<command>"`, which hides a command in a text. Denies a command from the Bash tool that it cannot parse, and asks for one from the PowerShell tool. Asks for a forced branch delete and for a git command that skips the Git hooks, in each spelling that git accepts, and when `uv`, `uvx` or `pipx` starts `hf` with a command that an ask rule lists. Denies a `gh` or `glab` filter that reads the environment, or that holds text which the shell builds (D46). Denies a command that switches the protection of `main` off: a write of `claude.allowMain` or of a `hook.*` setting, or a drop of `CLAUDECODE` (D45). |
| `guard_private_terms.py` | PreToolUse, file tools | Blocks a term from your own list when written into lessons, Claude memory or a `dotfiles` repo |
| `guard_live_checkout.py` | through `guard_bash` | Off until you list a clone in `~/.config/claude/live-checkout.txt`. Denies a Git write whose folder it cannot know. |

The advisory hooks (`after_python_edit`, `notify`, `log_prompts`, the weekly report of the deny log) and the opt-in Stop hooks (`test_gate`, `lesson_gate`) start with `py.sh --advisory`, or exit at once without their switch file. They never block your prompts.

**Safe git in hooks.** A hook runs git outside the sandbox, in the folder of the call. A repo config there can name commands that git runs even to read. Each git call of a hook switches these off: the file system monitor, Git hooks (files, and hooks that the config names), the signature program, filter, textconv, diff and merge drivers, git in submodules, and the lazy fetch of a partial clone. The values are right for one repo, so a gate loads them again when it goes to another folder. The code is `claude/hooks/_git.py`. The status line runs outside the sandbox too and uses the same values. Without them, it shows the branch and no count. The shell hooks also start Python isolated, so a `json.py` in the project folder is not loaded. Two limits:

- A change inside the work tree of a submodule does not start `test_gate` or `lesson_gate`.
- In a repo with its own `git lfs install --local`, that filter is off for the reads of a hook.

**Deny log.** Each block, deny or ask of a guard adds one line: date, hook, guard, kind, session id, check name. It never holds a path, a command or the reason text, because those can name a secret. The code is `claude/hooks/_deny_log.py`. At session start it shows you (not Claude) the report of the last 7 days, at most once in 7 days. The hook `log_prompts.py` (event `PermissionRequest`) adds a line of the kind `prompt` when a dialog opens that a guard asked for, so the report shows asks and real prompts apart (D39). It never decides. A failed write never changes the decision of a guard. Nothing is written in an eval run (`EVAL_RUN`), or without `CLAUDE_PLUGIN_DATA`, which Claude Code sets for plugin hooks.

The log is `deny-log.tsv` in `~/.claude/plugins/data/safe-lean-dotfiles-public/` (Windows: `%USERPROFILE%\.claude\plugins\data\safe-lean-dotfiles-public\`). To print the report:

| OS | Command, from the root of your clone |
|---|---|
| macOS, Linux | `python3 claude/hooks/_deny_log.py report` |
| Windows | `py -3 claude\hooks\_deny_log.py report` |

The report covers the last 30 days. `--days N` changes that, and `--log FILE` reads another log file.

**The Git hook for `main`.** The guards read the text of a command, so they do not see a `git` call in a script, an alias or a function. The opt-in step `install.py --only protect-main` adds `git/protect-main.sh` as a `reference-transaction` and a `pre-push` hook (Git 2.54 or later, D45). The hooks of a repo still run next to it.

| Topic | Fact |
|---|---|
| Who is checked | Only a process with `CLAUDECODE` set: Claude, and a `!` command that you type in Claude Code |
| What it writes | `~/.config/claude/protect-main.gitconfig`, which names the script in your clone, and an `[include]` of it at the top of `~/.gitconfig`. `git/config.shared` does not name the hook, so a `git pull` never switches it on. |
| What it allows | A first commit, a clone, a move to a commit that `origin/<branch>` has, a repo in a temp folder, a repo with `claude.allowMain` |
| Temp folders | macOS and Linux: `/tmp/`, `/var/folders/`. Windows: only `AppData\Local\Temp` below `Users`. |
| When it fails | Only exit 3 of the script stops Git. A missing or broken script prints "main is not protected" and stops nothing. |
| State | `install.py --check` says `ok`, `would`, `skipped` (old Git) or `warning` (switched off, script gone, sandbox cannot read it) |
| Limits | `env -i`, `git push --no-verify`, a direct write in `.git/refs`, a tool that does not use `git`, and `git branch -C x main` get past it. Only `origin` is trusted, so a pull from `upstream` into `main` stops. |

Git ends each command with an error when it may not read an included file. So `install.py` first lets the sandbox read the file, and refuses the step without that. If you remove that `allowRead` entry later, Git fails in the sandbox: run `install.py --only settings`.

**Removed hook names.** 0.6.0 deletes the 6 empty scripts of the hooks that 0.4.0 removed. A session that is still open from 0.3.0 or earlier calls them and stops. Restart Claude Code after the update.

The `guard_compound` check is not a security boundary. The sandbox and the network allowlist are the real control. A form is covered only if a test in `tests/test_guard_compound.py` covers it.

Change a hook: write the test first, run `uv run --no-project --with pytest --with pytest-xdist --with pre-commit pytest -q -n auto --dist worksteal tests`, raise `version` in `claude/.claude-plugin/plugin.json`, add a section to `CHANGELOG.md`, then run `claude plugin update safe-lean@dotfiles-public`. Claude Code copies a plugin once for each version. New hook entries load in the next session. Where `claude plugin list` shows that the plugin is read from your clone, the working tree runs, and a changed hook script runs at the next call.

## 4. Permissions (`settings.base.json`)

The full lists are in `claude/settings.base.json`. This is the shape of each one.

- **allow**: nothing in the base file. The sandbox file adds read-only git commands, `ls`, `uv run pytest` and `ruff check` (macOS and Linux only).
- **ask**: pushes, PR and MR creation, deletes (`rm`, `Remove-Item`, `git branch -d`, `git clean`, `git reset --hard`), writes through `gh` and `glab`, `gh pr checkout`, `gh repo sync` and `glab mr checkout` (they rewrite a checkout), installs (`brew`, `apt`, `winget`, `choco`, `scoop`, `uv tool install`, `npx`, `cargo install`), a crate release or login (`cargo publish`, `login`, `yank`, `owner`), plugin changes (`claude plugin enable|disable|install|uninstall|update`), the Hugging Face commands that publish or cost money, publishing an artifact, and the Gmail, Drive and Calendar connectors.
- **deny**: reading and editing credentials (`~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.azure`, `~/.kube`, git credentials, `.netrc`, `.npmrc`, Claude's own credentials, the cargo login files (`~/.cargo/credentials.toml`, `~/.cargo/credentials`), the Windows credential folders, `.env` in any folder), editing `.git/config` and `.git/hooks/` (in the current project and below `~/git`), editing the Rust toolchain (`~/.cargo/config.toml`, `~/.cargo/bin/`, `~/.rustup/`), `sudo`, `rm -rf /` and `rm -rf ~`, printing a `gh` or `glab` token, `npm` with `-g`, `npx --yes`, and the Hugging Face login and install script. `disableBypassPermissionsMode` turns off `--dangerously-skip-permissions`.
- **env**: `PYTHONUTF8=1`, `CLAUDE_CODE_SUBAGENT_MODEL=sonnet`, `DISABLE_ERROR_REPORTING=1`.
- `enableAllProjectMcpServers` is `false`, so a cloned repo cannot approve its own `.mcp.json` servers. `cleanupPeriodDays` is 90, so `/token-report` sees more than the default period.
- `blockReadsOutsideWorkingDirectories` is `true`. Use `/add-dir <folder>` to add a folder for one session.

These rules are strict on purpose. Native Windows has no sandbox, so the ask rules and the guards are the protection there (decision D32).

Avoid broad allow rules such as `Bash(bash *)` or `Bash(cd *)` in your own settings: they bypass the prompts.

## 5. The sandbox (macOS, Linux and WSL2)

Native Windows has no sandbox. There, every command asks in default mode, and the guards are the main protection. WSL2 has the sandbox: install Claude Code inside WSL2 to use it.

`claude/settings.sandbox.json` turns the sandbox on with `failIfUnavailable`, so on Linux you need `bubblewrap` and `socat` (`sudo apt install bubblewrap socat`). Network: `allowedDomains` lists GitHub, GitLab, PyPI and `ghcr.io`. It does not list crates.io, and the sandbox cannot write the cargo caches. The sandbox also hides the cargo login files and `CARGO_REGISTRY_TOKEN`. So a command that downloads crates asks first: sandboxed code could else change a crate source that a later build outside the sandbox compiles. In auto mode, the classifier can still approve another host. `/sandbox` shows the live state.

What can leave the sandbox, and what to check:

| Way out | What limits it | What you do |
|---|---|---|
| The file tools are not sandboxed. A write to `.git/hooks/` or `.git/config` (for example `core.fsmonitor`) makes a later git run code. | Deny rules below `~/git` and in the current project. `repo_setup.py protect` adds them for a repo elsewhere. | Run `/setup-repo` in a repo outside `~/git`. The hooks of submodules (`.git/modules/`) and bare repos are not covered. |
| `excludedCommands` (`gh`, `glab`, `forge.sh`) run outside the sandbox. A script can call git or one of them. | The ask rules and the prompt for a command outside the sandbox | Review before each merge |
| Code that Claude wrote runs outside the sandbox when you approve a commit or a push (Git hooks, pre-commit), or when `test_gate` runs | The prompt | Read the diff before you approve |
| The rest of the shared `.git/` stays writable, because worktrees need it | No PR review sees a change there | Review before each merge and pull |

Sandbox gotchas:

| Symptom | Cause | What to do |
|---|---|---|
| `gh` or `glab` fails with `x509`, `certificate signed by unknown authority`, or "token missing from the operating system keyring" (macOS) | The command ran inside the sandbox. The Go CLIs fail the macOS TLS check and cannot read the keychain there. `excludedCommands` matches only the start of the command. | Run `gh ...` or `glab ...` alone, not after `cd x &&` or `VAR=1`. Never run `gh auth login` for this. |
| A self-hosted GitLab fails to connect | Its host is not in `allowedDomains` | Add the host to `sandbox.network.allowedDomains` in your own `~/.claude/settings.json` |
| "Operation not permitted" on `.git/config` or `.git/hooks/`, for example `git init`, `git push -u`, or deleting a branch that has an upstream | The sandbox makes both read-only. The rest of `.git/` is writable, so `git add` and `git switch -c` work. | Run that one command outside the sandbox. Claude retries it, and you approve. |
| `git worktree add`, `move` or `remove` fails halfway | `.git/worktrees` is read-only in the sandbox | Run it outside the sandbox. Claude makes its own worktree with the `EnterWorktree` tool, which needs no such step. |
| Git warns that it cannot read the global ignore file, and `git add -A` stages a file that the list ignores | The sandbox hides the file. `install.py` opens the path in `core.excludesFile`, but the sandbox does not follow a link there. | Set `core.excludesFile` to the file itself, not to a link, and run `install.py` again |
| A signed `git commit` fails | Signing needs `~/.ssh`, which the sandbox hides | Same: Claude runs the commit outside the sandbox, and it asks you |
| A shell command cannot write `~/.zshrc`, `~/.bashrc` or another shell startup file | The sandbox always blocks them | Use the Edit tool, or edit the file yourself |
| `mktemp` with no template writes to `/var/folders` and fails (macOS) | `mktemp` ignores `TMPDIR` without a template | Give a template: `mktemp "$TMPDIR/x.XXXXXX"` |
| An empty root commit fails | `git switch --orphan` writes state that the sandbox denies | Use `git mktree </dev/null`, `git commit-tree` and `git branch` |
| The first `pre-commit run` in a repo fails with a proxy or TLS error | `pre-commit` drops the proxy login that git needs | Run `pre-commit run --all-files` once in a normal terminal. Then the cache is full and the sandbox works. |
| `hf` fails with `OSStatus -26276` (macOS) | Python TLS and the Rust Xet client both fail the macOS check in the sandbox | Run it as `SSL_CERT_FILE=/etc/ssl/cert.pem HF_HUB_DISABLE_XET=1 hf ...`, for that command only |
| `ccusage` shows no use inside the sandbox | The sandbox hides `~/.claude/projects` | The `token-report` skill runs it outside the sandbox, and it asks you |
| `defaults write` fails, `scripts/macos-defaults.sh` stops (macOS) | `defaults` writes `~/Library/Preferences`, which the sandbox denies | Run `./install.sh --only macos` outside the sandbox, in your own terminal |
| `soffice` hangs (LibreOffice) | It needs a private profile folder | Run it with `--headless` and `-env:UserInstallation=file://<dir>` |
| Claude Code stops: the sandbox is not available (Linux) | `bubblewrap` or `socat` is missing | Install both |

Never fix a TLS error with a CA variable in `env`, `--trusted-host` or an `excludedCommands` entry. Each one applies to every command.

## 6. Plugins

The marketplace `dotfiles-public` (the folder `claude/`) lists six plugins. `install.py` installs only `safe-lean`. The others are optional: install one with `claude plugin install <name>@dotfiles-public`.

| Plugin | Where | Source and license |
|---|---|---|
| `safe-lean` | `claude/` | This repo |
| `writing-skills` | `claude/plugins/writing-skills/` | This repo |
| `anthropic-skills` | `claude/plugins/anthropic-skills/` | Anthropic, Apache 2.0, unmodified |
| `ecc-picks` | `claude/plugins/ecc-picks/` | One skill from a third-party repo, MIT |
| `hf-picks` | `claude/plugins/hf-picks/` | One skill from Hugging Face, Apache 2.0 |
| `ui-picks` | `claude/plugins/ui-picks/` | One skill from a third-party repo, MIT, with 2 local changes |

`safe-lean` also has one agent, `second-opinion` (`claude/agents/`): a read-only review of one plan, decision or failure. The [user guide](../GUIDE.md), section 8, says when Claude starts it.

Before you install a third-party plugin, read its `hooks/` and scripts. `claude/plugin-hooks.lock` holds a sha256 of the hook and MCP config of each third-party plugin that you reviewed, and `claude/plugin_lock.py` checks it. Each plugin folder has a README with the pinned version and the update steps.

Each installed plugin adds its skill descriptions to every session. Leave a plugin that you do not use uninstalled or disabled. Enable one for one repo: `claude plugin enable <name>@dotfiles-public --scope local`.

## 7. Manual steps (once per machine)

1. **Git identity.** The install never sets it. Run `git config --global user.name "<your name>"` and `git config --global user.email "<your email>"`. Use your noreply address on a public host.
2. **Signed commits (optional).** Make a key (`ssh-keygen -t ed25519`), add it to your host as a signing key, then run `git config --global gpg.format ssh`, `git config --global user.signingkey <path to the .pub file>` and `git config --global commit.gpgsign true`.
3. **Private terms (optional).** Write one term per line in `~/.config/claude/private-terms.txt` (Windows: `%USERPROFILE%\.config\claude\private-terms.txt`). Keep this file out of every repo. `install.py --check` shows how many terms the list blocks, and warns when there are none. It never prints a term.
4. **Opt-in hooks (optional).** Create `~/.config/claude/test-gate` or `~/.config/claude/lesson-gate` (an empty file) to turn on `test_gate` or `lesson_gate`.

## 8. Check that it works

```
claude plugin list                                        # safe-lean is enabled
uv run --no-project --with pytest --with pytest-xdist --with pre-commit pytest -q -n auto --dist worksteal tests   # all pass
```

In a new Claude Code session:

- Ask Claude to run `pip install requests`. It is blocked and suggests `uv add`.
- On `main` in a repo, ask for a commit. It is blocked and suggests `git switch -c`.
- Ask Claude to read `~/.ssh/id_rsa`. It is blocked.
- `/hooks` lists the hooks. `/token-report` shows today's tokens.

## 9. Day to day

| I want to | Do this |
|---|---|
| Start a project (Python or Rust) | `/new-project` in Claude |
| Start a repo for Claude | `/setup-repo` in Claude |
| Add a package to a project | `uv add <name>` (never pip) |
| Add a tool to my machine | `python3 install.py pkg add <name>`, then `pkg keep <name>` to keep it |
| Change a hook or skill | Branch, test, PR. After the merge: `git pull`, run the install again, restart Claude Code. |
| See token use | `/token-report`, `/cost` |
| Undo the install | The "Reverse procedure" section of the [README](../README.md) |
