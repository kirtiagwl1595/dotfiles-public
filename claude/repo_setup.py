"""Bring a repo (or each repo under a folder) up to the Claude-forward setup. The setup-repo
skill runs it.

Per repo: a managed .gitignore block, .claude/settings.json (merged, never replaced), the
quiet-pytest block for uv projects, then one commit on branch chore/claude-forward. The setup is
judged and built from the default branch, whatever is checked out, and the checkout is never
switched. Dirty repos are skipped; nothing is pushed. Standard library only, Python 3.9+. On
Windows (no sandbox) the project settings get no Bash allow rules: every command there keeps its
approval prompt.

  repo_setup.py plan  [ROOT]     report only, changes nothing (ROOT: a repo or a folder of repos; default: here)
  repo_setup.py apply [ROOT]     make the changes
  repo_setup.py apply [ROOT] --untrack   also git rm --cached tracked personal/secret files (opt-in)
  repo_setup.py team  [REPO]     print the team owner (exit 0), or nothing for your own repo (exit 1);
                                 exit 2 when your login is unknown, as in the sandbox
  repo_setup.py docs   [REPO] [--ref=REF]   check each .md file of the project standard; changes nothing
  repo_setup.py layout [REPO] [--ref=REF]   check the folder rules (LAYOUT-RULES.md); changes nothing
  repo_setup.py ci     [REPO] [--ref=REF]   check the local CI: script, hook, this clone (D48); changes nothing
  repo_setup.py protect [REPO]   lock .git hooks and config in local settings, outside ~/git; no commit

plan and apply over a folder of repos set up none that ~/.config/claude/not-mine.txt lists.
Start it through the plugin's Python launcher (Windows: `python3` can be the Store stub):
  bash "${CLAUDE_PLUGIN_ROOT}/hooks/py.sh" ../repo_setup.py plan "$PWD"
"""

import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

import setup_ci
import setup_docs
import setup_layout
from merge_settings import merge

HERE = (
    Path(__file__).resolve().parent
)  # claude/ in the repo, the version folder in the plugin cache
# Appended, not first: a module in hooks/ must never shadow the stdlib or merge_settings
sys.path.append(str(HERE / "hooks"))
from _git import GIT_NO_FETCH
from _private_names import ENV_IGNORE, env_name

BRANCH = "chore/claude-forward"
SUBJECT = "Claude-forward setup: gitignore, project settings"
START, END = (
    "# >>> claude-forward (dotfiles) >>>",
    "# <<< claude-forward (dotfiles) <<<",
)  # the same markers as the dotfiles setup, so a repo never gets two blocks

# Personal per-repo folders: lessons and audit reports quote code and are never committed.
# loop-runs: a removed skill wrote it, and a repo can still hold one.
PERSONAL_DIRS = [".claude/lessons/", ".claude/audits/", ".claude/loop-runs/"]

IGNORE = {
    "common": [
        ".DS_Store",
        "~$*",
        *ENV_IGNORE,
        "CLAUDE.local.md",
        ".claude/settings.local.json",
        *PERSONAL_DIRS,
        ".claude/worktrees/",
        "graphify-out/cache/",
    ],
    "python": [
        ".venv/",
        "__pycache__/",
        ".ipynb_checkpoints/",
        ".pytest_cache/",
        ".ruff_cache/",
        "data/raw/",
    ],
    "r": [".Rhistory", ".RData", ".Rproj.user/", "*_cache/", "*.knit.md"],
    "node": ["node_modules/", ".next/", "dist/"],
}
# Native Windows has no sandbox: an allow rule there runs the command with no question
ALLOW = (
    {}
    if os.name == "nt"
    else {
        "python": ["Bash(uv run pytest:*)", "Bash(uv run ruff:*)", "Bash(uv add:*)"],
        "r": ["Bash(Rscript:*)"],
        "node": ["Bash(npm test:*)", "Bash(npm run lint:*)"],
    }
)
# The files that declare a project of their own: what decides about the Python permissions
PYTHON_PROJECT = {
    *("pyproject.toml", "setup.py", "setup.cfg", "Pipfile"),
    *("environment.yml", "environment.yaml"),
}
OTHER_PROJECT = {
    *("Cargo.toml", "package.json", "go.mod"),
    *("pom.xml", "build.gradle", "build.gradle.kts"),
    *("CMakeLists.txt", "Gemfile", "composer.json", "Package.swift"),
}


def git(repo, *args, check=False):
    p = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=check,
    )
    return p.stdout.strip() if p.returncode == 0 else ""


def git_out(repo, *args):
    """Output as it is. An error raises: an empty answer would read as "nothing to do"."""
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout


def file_names(repo, *args):
    """NUL-separated names. A name that is not UTF-8 gets escapes, not a crash."""
    listed = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, check=True
    ).stdout.decode(errors="backslashreplace")
    return [name for name in listed.split("\0") if name]


def ok(repo, *args):
    return (
        subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, check=False
        ).returncode
        == 0
    )


class Tip:
    """The committed files at one ref. The setup is judged on these, not on the checkout."""

    def __init__(self, repo, ref):
        self.repo, self.ref = repo, ref
        # refs/remotes/origin/main -> origin/main; a name that the user typed stays as it is
        self.name = ref.split("/", 2)[-1] if ref.startswith("refs/") else ref
        self.files = file_names(
            repo, "ls-tree", "-r", "-z", "--full-tree", "--name-only", ref
        )

    def read(self, path):
        if path not in self.files:
            return None
        return git_out(self.repo, "show", f"{self.ref}:{path}")

    def text(self, path):
        """For a check only: it follows a link in the repo, and any encoding is good enough."""
        out = subprocess.run(
            ["git", "-C", str(self.repo), "cat-file", "--batch", "--follow-symlinks"],
            input=f"{self.ref}:{path}\n".encode(),
            capture_output=True,
            check=True,
            env={**os.environ, **GIT_NO_FETCH},  # .git/config names the fetch command
        ).stdout
        head, _, text = out.partition(b"\n")
        # The tree lists the file, so only its content is not here
        if head.endswith(b" missing"):
            raise Refused(
                f"{path} on {self.name} is not on this disk (partial clone):"
                " check out that branch once, then run again"
            )
        # A link that leaves the repo or leads nowhere has another word here, and no text.
        # --batch adds one newline after the text
        return text[:-1].decode("utf-8", errors="replace") if b" blob " in head else ""

    def listed_text(self, path):
        """text(), or None for a file that this ref does not have."""
        return self.text(path) if path in self.files else None

    def ignores(self, path, read=None):
        """check-ignore reads only a work tree, so give it one with this ref's ignore files.

        `read`: listed_text for a check that must not fetch.
        """
        read = read or self.read
        if path in self.files:
            return False
        common = git_out(self.repo, "rev-parse", "--git-common-dir").strip()
        with tempfile.TemporaryDirectory(prefix="claude-forward-") as tmp:
            # as_posix: the names from git have forward slashes, also on Windows
            for rel in (".gitignore", (Path(path).parent / ".gitignore").as_posix()):
                text = read(rel)
                if text is not None:
                    (Path(tmp) / rel).parent.mkdir(parents=True, exist_ok=True)
                    (Path(tmp) / rel).write_bytes(text.encode("utf-8"))
            return ok(
                tmp,
                f"--git-dir={(self.repo / common).resolve()}",
                f"--work-tree={tmp}",
                *("check-ignore", "-q", "--no-index", path),
            )


def default_tip(repo):
    """The branch that a PR targets (as in forge.sh), else the local main or master.

    None when there is no such branch: nothing to judge a setup on.
    """
    head = git(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")
    names = ("remotes/origin/main", "remotes/origin/master", "heads/main")
    for ref in [head, *(f"refs/{n}" for n in names), "refs/heads/master"]:
        if ref and ok(repo, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}"):
            return Tip(repo, ref)
    return None


_users = {}


def team_owner(repo):
    """The owner of a team repo (origin not under your own username), else None.

    No origin → yours. Unknown login → treated as a team repo, so it is never touched by mistake.
    """
    url = git(repo, "remote", "get-url", "origin")
    if not url:
        return None
    rest = url.split("://", 1)[-1].split("@", 1)[-1]
    host, _, path = (
        rest.replace(":", "/", 1).partition("/")
        if "://" not in url
        else rest.partition("/")
    )
    host = host.split(":")[0]
    owner = path.split("/")[0]
    if host not in _users and os.environ.get("FORGE_GIT_USER"):
        _users[host] = os.environ[
            "FORGE_GIT_USER"
        ].lower()  # what forge.sh whoami would say
    if host not in _users:
        p = subprocess.run(
            ["bash", str(HERE / "forge.sh"), "whoami", host],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        _users[host] = p.stdout.strip().lower()
    # No owner in the URL and no login are both empty: that is not a match
    return None if owner and owner.lower() == _users[host] else owner or "?"


def find_repos(root):
    if (root / ".git").exists():  # ROOT is one repo (the setup-repo skill)
        return [root]
    return [
        p.parent for p in sorted(root.glob("*/.git")) + sorted(root.glob("*/*/.git"))
    ]


def languages(files):
    langs = []
    if "pyproject.toml" in files or any(f.endswith((".py", ".ipynb")) for f in files):
        langs.append("python")
    if any(f.endswith((".R", ".r", ".Rmd", ".Rproj")) for f in files):
        langs.append("r")
    if "package.json" in files:
        langs.append("node")
    return langs


def declares_python(path):
    file = Path(path)
    return file.name in PYTHON_PROJECT or (
        file.suffix == ".txt"
        and (file.name.startswith("requirements") or file.parent.name == "requirements")
    )


def permitted(files, langs):
    """The languages whose commands Claude may run without a question.

    In a repo with a project of another language at its root, Python files are helpers unless
    Python declares a project too: `uv add` installs packages, and there is nothing to add to.
    With no project of any language (loose scripts, notebooks), Python is what the repo is.
    .gitignore takes all of `langs`: an unused line costs nothing.
    """
    helper = OTHER_PROJECT & set(files) and not any(map(declares_python, files))
    return [lang for lang in langs if not (helper and lang == "python")]


def gitignore_text(old, langs):
    """The .gitignore text with our block replaced where it is, else added at the end.

    None if the block is current. The lines around it are the user's: they stay as they are,
    in their order, so a line after the block is neither moved nor a reason to call it old.
    """
    block = [START, "# Managed by the setup-repo skill; edit outside this block."]
    for key in ["common", *langs]:
        block += IGNORE[key]
    block.append(END)
    lines = old.splitlines()
    if START in lines and END in lines[lines.index(START) :]:
        first = lines.index(START)
        after = lines.index(END, first) + 1
        if lines[first:after] == block:
            return None
        lines[first:after] = block
    else:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += [*([""] if lines else []), *block]
    return "\n".join(lines) + "\n"


def settings_text(tip, langs):
    path = ".claude/settings.json"
    if tip.ignores(path):
        return None  # the team ignores .claude/ on purpose: leave it alone
    old = tip.read(path)
    try:
        user = {} if old is None else json.loads(old)
    except ValueError:
        sys.exit(f"{tip.repo / path} on {tip.name}: not valid JSON")
    base = {
        "permissions": {"allow": [a for lang in langs for a in ALLOW.get(lang, [])]}
    }
    merged = merge(user, base)
    # With no rule to add, a file that exists stays as its owner wrote it
    if old is not None and (merged == user or not base["permissions"]["allow"]):
        return None
    return json.dumps(merged, indent=2) + "\n"


def pytest_block(old, langs):
    if "python" not in langs or old is None or "[tool.pytest.ini_options]" in old:
        return None
    block = (HERE / "templates/pyproject-pytest.toml").read_text(encoding="utf-8")
    return old.rstrip("\n") + "\n" + block


def changes(tip, langs, allow):
    """{relative path: new text} for every file that needs to change at this tip.

    `allow` is permitted() of the default branch, also when `tip` is our setup branch.
    """
    texts = {
        ".gitignore": gitignore_text(tip.read(".gitignore") or "", langs),
        ".claude/settings.json": settings_text(tip, allow),
        "pyproject.toml": pytest_block(tip.read("pyproject.toml"), langs),
    }
    return {rel: text for rel, text in texts.items() if text is not None}


class Refused(Exception):
    """A file that is not written; the message says why."""


def sure_owner(repo):
    """team_owner() for one repo, where a guess would set up your own repo as a team repo."""
    owner = team_owner(repo)
    # An origin on this disk has no host (a Windows drive letter is one letter), so no login
    # can be missing
    if owner and any(len(host) > 1 and not login for host, login in _users.items()):
        raise Refused(
            "your login on the Git server is unknown, so this can be your repo or a team repo."
            " The sandbox hides the login: run this command with the sandbox off."
            " If you have no login there, set FORGE_GIT_USER to your username on that server"
        )
    return owner


LOCAL = ".claude/settings.local.json"


def main_checkout(repo):
    """The main checkout of `repo`: worktrees share its .git and read its local settings."""
    common = git(repo, "rev-parse", "--git-common-dir")
    if not common:
        raise Refused(f"{shown(repo)}: not a git repo")
    folder = (repo / common).resolve()
    if folder.name != ".git":
        raise Refused(f"{shown(repo)}: no plain checkout (bare repo or submodule)")
    return folder.parent


def covered(main):
    """True where settings.base.json already locks .git: below ~/git."""
    return (Path.home() / "git").resolve() in main.parents


def protection(repo):
    """(file, new text) that locks the repo's .git hooks and config, or None if nothing to write.

    Not in changes(): those are committed, and team or dirty repos skip them. These rules hold
    absolute paths, so they go to the ignored local settings of the main checkout (probe P10).
    """
    main = main_checkout(repo)
    if covered(main):
        return None
    if set("*?[]{}()!\\") & set(str(main)):
        raise Refused(
            f"{shown(main)}: this path cannot be written as a permission rule"
        )
    path = main / LOCAL
    # This runs outside the sandbox: a planted link would choose what it overwrites
    if path.is_symlink() or path.parent.is_symlink():
        raise Refused(f"{shown(path)}: is or is below a symlink, not written")
    if not ok(main, "check-ignore", "-q", LOCAL):
        raise Refused(
            f"{shown(path)}: git does not ignore it, not written (install.sh --only git links the global ignore)"
        )
    try:
        user = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except ValueError:
        raise Refused(f"{shown(path)}: not valid JSON") from None
    wanted = [f"Edit(/{main}/.git/{name})" for name in ("config", "hooks/**")]
    merged = merge(user, {"permissions": {"deny": wanted}})
    try:
        locked = set(wanted) <= set(merged["permissions"]["deny"])
    except (TypeError, KeyError):
        locked = False
    if not locked:  # merge lets the user's value win, so another shape stays as it is
        raise Refused(f"{shown(path)}: permissions.deny is not a list")
    return None if merged == user else (path, json.dumps(merged, indent=2) + "\n")


def write_protection(todo):
    path, text = todo
    path.parent.mkdir(exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def protect(repo):
    """The `protect` command. Returns the exit code."""
    try:
        main, todo = main_checkout(repo), protection(repo)
        if todo:
            write_protection(todo)
    except (Refused, OSError) as e:
        print(f"repo_setup.py protect: {e}", file=sys.stderr)
        return 2
    if covered(main):
        print(
            f"  ✓ {main.name}: below ~/git, so its .git hooks and config are covered"
            " by the deny rules that install.py writes to the user settings"
        )
    else:
        print(
            f"  ✓ {main.name}: .git hooks and config locked in {LOCAL} (not committed)"
        )
    return 0


def tracked_personal(files):
    return [
        f
        for f in files
        if env_name(Path(f).name)
        or Path(f).name == "CLAUDE.local.md"
        or f.endswith(".claude/settings.local.json")
        or any(f"/{d}" in f"/{f}" for d in PERSONAL_DIRS)
    ]


# Outside Git: tracked files here hold no repo names, and a mark in a repo would change it
NOT_MINE = ".config/claude/not-mine.txt"
ERROR_LINES = 30  # of a failed commit check: enough for a pytest summary
# One line for each end state of a repo; "nothing" prints only its warnings
MESSAGES = {
    "team": "  ✓ {name}: team repo, skipped (only your own repos are changed; SAFE_LEAN_REPOS_ALL=1 for all)",
    "done": "  ✓ {name} is Claude-forward{note}",
    "pending": "  ✓ {name}: ready on {branch}, waiting for you to {next}{note}",
    # The note comes before the remedy: the remedy can end in a command to copy
    "stale": "  ! {name}: {branch} is stale ({why}), do not merge it as setup.{note} {remedy}",
    "dirty": "  ! {name}: has uncommitted changes, skipped (commit or stash, then run again){note}",
    "not_mine": "  ✓ {name}: not yours to set up, skipped (listed in ~/"
    + NOT_MINE
    + ")",
    "no_base": "  ! {name}: no default branch with files (origin/HEAD, main or master), skipped until work is merged there",
    "nothing": "",
    "todo": "  → {name} [{langs}]: {what} on branch {branch}{note}",
    "detached": "  ! {name}: detached HEAD, skipped (switch to a branch, then run again){note}",
    "failed": "  ! {name}: failed, nothing changed{err}",
    "committed": "  → {name}: committed on {branch} ({what}); not pushed{note}",
}


def setup_branch(repo, base):
    """Our branch, local or else on origin, when it has commits that the default branch lacks."""
    for ref in (f"refs/heads/{BRANCH}", f"refs/remotes/origin/{BRANCH}"):
        if ok(repo, "rev-parse", "-q", "--verify", ref) and (
            not base or git_out(repo, "rev-list", "-n1", f"{base.ref}..{ref}")
        ):
            return Tip(repo, ref)
    return None


def staleness(base, branch, langs, allow):
    """Why a merge of our branch would not bring today's setup alone, or ''.

    Our setup commit is the first one that the branch adds. Commits after it are fine:
    /setup-repo puts CLAUDE.md and docs there.
    """
    span = f"{base.ref}..{branch.ref}"
    added = git_out(
        base.repo, "log", "--reverse", "--first-parent", "--format=%s", span
    )
    if added.splitlines()[:1] != [SUBJECT]:
        return f"built on work that is not on {base.name}"
    return "older setup" if changes(branch, langs, allow) else ""


def shown(path):
    """A path as the user sees it: forward slashes on every OS. git and both Windows shells
    take them, so one printed hint works everywhere."""
    return path.as_posix() if hasattr(path, "as_posix") else str(path)


def secret_warnings(name, personal, root, can_untrack):
    """The lines that name tracked personal files, and how to untrack them."""
    if not personal:
        return []
    tracked = (
        f"  ! {name}: personal/secret files are tracked: {', '.join(personal)}."
        " They stay in git history: rotate any key in them."
    )
    if not can_untrack:
        return [tracked]
    hint = (
        "      To untrack (copy the files first: merging that commit deletes them from disk):"
        f" repo_setup.py apply {shown(root)} --untrack"
    )
    return [tracked, hint]


def next_step(repo, base):
    """What you can do with a ready branch."""
    if ok(repo, "remote", "get-url", "origin"):
        return "push + merge it (PR/MR)"
    return f"merge it into {base.name} (no remote)" if base else ""


def stale_remedy(repo, base, branch):
    """The safe next step for a stale branch. It never says to delete or close anything.

    A rename is safe only for a local branch that holds setup commits and nothing else:
    other work can live only there, and a pushed branch can have a PR, or be the base of one.
    """
    at = f"git -C {shlex.quote(shown(repo))}"
    span = f"{base.ref}..{branch.ref}"
    setup_only = set(git_out(repo, "log", "--format=%s", span).splitlines()) == {
        SUBJECT
    }
    pushed = ok(repo, "rev-parse", "-q", "--verify", f"refs/remotes/origin/{BRANCH}")
    if setup_only and not pushed:
        return f"Rename it, then run again: {at} branch -m {BRANCH} {BRANCH}-old"
    return (
        "Keep it: other work or an open PR/MR can depend on it. Review it first:"
        f" {at} log --oneline {base.name}..{branch.name}"
    )


def tips_to_read(repo, base, branch):
    """The refs that show the state of a repo: our branch alone, if it has all of the default branch.

    When the 2 branches have diverged, nobody can tell a branch that waits from one that a squash
    merge left behind. So both are read.
    """
    tips = [tip for tip in (base, branch) if tip and tip.files]
    if len(tips) == 2 and ok(repo, "merge-base", "--is-ancestor", base.ref, branch.ref):
        return [branch]
    return tips


def docs_found(tips):
    """{doc: what it needs}. Docs can wait on our branch for a merge.

    With 2 tips, the better state of each doc counts.
    """
    found = {}
    for tip in tips:
        for rel, why in setup_docs.check(tip.files, tip.text).items():
            found[rel] = min(found.get(rel, why), why, key=setup_docs.rank)
    return found


def newer_than(tip, card, paths):
    """The paths that have a commit after the last one of the card, at this tip."""

    def last_commit(span, path):
        return subprocess.run(
            ["git", "-C", str(tip.repo), "rev-list", "-n1", span, "--", path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,  # only a hint: history that is not on this disk gives none
            env={**os.environ, **GIT_NO_FETCH},
        ).stdout.strip()

    last = last_commit(tip.ref, card)
    return [x for x in paths if last and last_commit(f"{last}..{tip.ref}", x)]


def layout_found(tips, local=None):
    """(the open faults and hints, {name: reason} of the accepted ones). A fault counts at every tip.

    `local`: the checkout of a team repo. A map in it that is out of Git is read from the disk.
    """
    results = []
    for tip in tips:
        files, read, folder = list(tip.files), tip.text, setup_layout.MAP
        if local and f"{folder}/README.md" not in files:
            folder = setup_layout.LOCAL_MAP
            on_disk = {
                p.relative_to(local).as_posix(): p
                for p in (local / folder).glob("*.md")
                if p.is_file() and not p.is_symlink()
            }
            files = [f for f in files if f not in on_disk] + list(on_disk)

            def read(path, tip=tip, on_disk=on_disk):
                if path in on_disk:
                    return on_disk[path].read_text(encoding="utf-8", errors="replace")
                return tip.text(path)

        results.append(
            setup_layout.Layout(
                files,
                read,
                lambda path, tip=tip: tip.ignores(path, tip.listed_text),
                lambda card, paths, tip=tip: newer_than(tip, card, paths),
                folder,
            ).check()
        )
    if not results:
        return [], {}
    faults, accepted = results[-1]
    for other, _ in results[:-1]:
        faults = [f for f in faults if f in other]
    return faults, accepted


def layout_count(tips):
    """One phrase for the note, or ''. The docs check names a missing AGENTS.md."""
    faults, _ = layout_found(tips)
    n = sum(f.hard and f.why != "missing" for f in faults)
    return f"{n} layout fault{'s' if n > 1 else ''}" if n else ""


def docs_note(repo, base, branch, stale=False):
    """The docs to fix in this repo (D40), or ''. /setup-repo offers each fix.

    /setup-repo stops at a stale setup branch, so there it is the step after that.
    """
    try:
        tips = tips_to_read(repo, base, branch)
        fixes = setup_docs.to_fix(docs_found(tips))
        if count := layout_count(tips):
            fixes.append(count)
    except Refused as e:
        return f"  (docs not checked: {e})"
    if not fixes:
        return ""
    first = "after that branch is sorted out, " if stale else ""
    return f"  ({first}run `claude` there, then /setup-repo: {', '.join(fixes)})"


def check(mode, path, refs):
    """The `docs`, `layout` and `ci` commands: they change nothing. Returns the exit code.

    `refs`: each --ref argument as typed. The last one names the commit to read.
    """

    def stop(why):
        print(f"repo_setup.py {mode}: {why}", file=sys.stderr)
        return 2

    ref = None
    if refs:
        flag, _, ref = refs[-1].partition("=")
        if flag != "--ref" or not ref:
            return stop(f"{refs[-1]}: give the ref as --ref=REF")
    top = git(path, "rev-parse", "--show-toplevel")
    if not top:
        return stop(f"{shown(path)}: no git checkout")
    repo = Path(top)
    try:
        owner = sure_owner(repo)
        if ref:
            found = not ref.startswith("-") and ok(
                repo, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}"
            )
            if not found:
                return stop(f"{shown(repo)}: no commit for the ref {ref}")
            tips = [Tip(repo, ref)]
        else:
            base = default_tip(repo)
            tips = tips_to_read(repo, base, setup_branch(repo, base))
        if mode != "layout" and owner:  # only your own file: it is on the disk
            tips = []
        elif not tips:
            return stop(f"{shown(repo)}: no default branch with files")
        if mode == "layout":
            print_layout(tips, repo, owner)
        elif mode == "ci":
            print_ci(tips, repo, owner)
        else:
            print_docs(tips, repo, owner)
    except Refused as e:
        return stop(str(e))
    return 0


def print_layout(tips, repo, owner):
    """One line for each fault of the folder rules."""
    faults, accepted = layout_found(tips, repo if owner else None)
    team = f"team repo of {owner}, its files belong to the team: " if owner else ""
    print(f"  {team}the committed files on {' and '.join(tip.name for tip in tips)}")
    for fault in faults:
        print(f"  {'!' if fault.hard else '~'} {fault.name}: {fault.why}")
    for name, reason in accepted.items():
        print(f"  = {name}: {reason}")
    if not any(fault.hard for fault in faults):
        print("  ✓ no open layout fault")


def ci_found(repo, tips):
    """The faults of the local CI. A fault counts only at every tip, as in layout_found()."""

    def installed(stage):
        # --git-path also gives the shared hooks folder in a linked worktree, and core.hooksPath
        path = repo / git(repo, "rev-parse", "--git-path", f"hooks/{stage}")
        return path.is_file() and "pre-commit" in path.read_text(
            encoding="utf-8", errors="replace"
        )

    remote = ok(repo, "remote", "get-url", "origin")
    results = [setup_ci.check(t.files, t.text, installed, remote) for t in tips]
    return [f for f in results[-1] if all(f in other for other in results[:-1])]


def print_ci(tips, repo, owner):
    """One line for each fault of the local CI."""
    if owner:
        mine = repo / setup_ci.LOCAL_SCRIPT
        faults = [setup_ci.Fault(setup_ci.LOCAL_SCRIPT, "missing", False)]
        if mine.is_file():
            text = mine.read_text(encoding="utf-8", errors="replace")
            faults = setup_ci.script_faults(setup_ci.LOCAL_SCRIPT, text)
        print(f"  team repo of {owner}: only your own file is checked")
    else:
        faults = ci_found(repo, tips)
        print(f"  the committed files on {' and '.join(tip.name for tip in tips)}")
        if not any(setup_ci.has_checks(tip.files) for tip in tips):
            print("  ✓ no project and no tests here, so there is nothing to run")
            return
    for fault in faults:
        print(f"  {'!' if fault.hard else '~'} {fault.name}: {fault.why}")
    if not any(fault.hard for fault in faults):
        print("  ✓ no open fault in the local CI")


def print_docs(tips, repo, owner):
    """One line for each doc of the standard."""
    if owner:
        found = {"CLAUDE.local.md": setup_docs.check_team(repo)}
        head = f"team repo of {owner}: only your own file is checked"
    else:
        found = docs_found(tips)  # read first: a failure must not leave half a report
        head = f"the committed docs on {' and '.join(tip.name for tip in tips)}"
    print(f"  {head}")
    for rel, why in found.items():
        print(f"  ! {rel}: {why}" if why else f"  ✓ {rel}")


def repo_name(repo, root):
    return shown(repo.relative_to(root)) if repo != root else repo.name


def file_id(path):
    """Equal for 2 spellings of one folder: a link, or other case on a Mac or Windows disk."""
    st = path.stat()
    return st.st_dev, st.st_ino


def git_dir_id(repo):
    """file_id() of the .git folder that a repo shares with all its worktrees, as a set."""
    common = git(repo, "rev-parse", "--git-common-dir")
    return {file_id(repo / common)} if common else set()


def listed_folder(entry):
    """The folder that one line of the list names, or None."""
    path = Path(os.path.expanduser(entry))
    if not path.is_absolute():  # would depend on where the run started
        return None
    path = path.resolve()
    try:
        path.stat()  # not exists(): it hides a folder that cannot be read
    except (FileNotFoundError, NotADirectoryError):
        return None
    return path


def listed_ids(folder):
    """What marks a repo: the folder, and its .git if it is a repo or a worktree of one."""
    own_git = git_dir_id(folder) if (folder / ".git").exists() else set()
    return {file_id(folder)} | own_git


def repo_ids(repo):
    """What a line of the list can name to mark this repo: itself, a folder above it, its .git."""
    path = repo.resolve()
    return {file_id(p) for p in (path, *path.parents)} | git_dir_id(repo)


def read_not_mine():
    """{line: folder or None} of the list; {} when there is no list."""
    path = Path.home() / NOT_MINE
    try:
        text = path.read_text(
            encoding="utf-8-sig"
        )  # Windows editors add a byte order mark
    except FileNotFoundError:
        if path.is_symlink():  # a list is meant to be there
            raise
        return {}
    lines = (line.strip() for line in text.splitlines())
    return {x: listed_folder(x) for x in lines if x and not x.startswith("#")}


def not_mine(root, repos):
    """(repos that the list marks, warning lines, False if the list could not be read).

    The list is for the bulk run: a call for one repo names what the user wants.
    """
    if (root / ".git").exists():
        return set(), [], True
    marked, lines = set(), []
    place = shown(root).replace(shown(Path.home()), "~", 1)
    try:
        listed = read_not_mine()
        ids = {repo: repo_ids(repo) for repo in repos} if listed else {}
        for entry, folder in listed.items():
            wanted = listed_ids(folder) if folder else set()
            hits = {repo for repo, own in ids.items() if own & wanted}
            marked |= hits
            # A folder outside this scan can be right for a run over another folder
            if not hits and (not folder or root.resolve() in (folder, *folder.parents)):
                lines.append(
                    f"  ! ~/{NOT_MINE}: {entry} is no repo below {place}, so this mark has no effect"
                )
    except (OSError, ValueError, RuntimeError) as e:  # RuntimeError: a link loop
        line = (
            f"  ! ~/{NOT_MINE}: cannot be read ({e}), so no setup is committed in this"
            " run (fix the file, then run again)"
        )
        return set(), [line], False
    return marked, lines, True


def status(repo, root, untrack, marked=False):
    """(end state, warnings, facts) for one repo. It changes nothing.

    The setup is judged on the default branch and on our branch, never on what is checked out.
    The warnings cover all three and come first, so that no end state can hide them.
    """
    name = repo_name(repo, root)
    # SAFE_LEAN_REPOS_ALL=1 is for this bulk run only: `team`, `docs` and `layout` decide
    # what is shared
    everything = os.environ.get("SAFE_LEAN_REPOS_ALL") == "1"
    team = repo != root and not everything and team_owner(repo)
    base = default_tip(repo)
    branch = setup_branch(repo, base)
    seen = set(file_names(repo, "ls-files", "-z"))
    for tip in filter(None, (base, branch)):
        seen.update(tip.files)
    skip = team or marked  # nothing is judged: the files are not ours to change
    langs, todo, why, untrackable, done = [], {}, "", [], False
    if base and not skip:
        langs = languages(base.files)
        allow = permitted(base.files, langs)
        todo = changes(base, langs, allow)
        done = not todo and not tracked_personal(base.files)
        if not done:
            why = staleness(base, branch, langs, allow) if branch else ""
            # Only where an --untrack run would commit, so that the hint is never a dead end.
            # Not on a branch that is only fetched: the commit hooks would run its scripts.
            fetched_only = branch and not branch.ref.startswith("refs/heads/")
            if not why and not fetched_only:
                untrackable = tracked_personal((branch or base).files)
    warnings = secret_warnings(
        name, tracked_personal(sorted(seen)), root, untrackable and not untrack
    )
    facts = {
        "name": name,
        "branch": BRANCH,
        "note": "" if skip else docs_note(repo, base, branch, bool(why)),
        # Every key that a MESSAGES line can name, so a new placeholder cannot raise KeyError
        "langs": "",
        "what": "",
        "err": "",
        "why": why,
        "next": next_step(repo, base),
        "remedy": stale_remedy(repo, base, branch) if base and branch and why else "",
        "start": "",
        "todo": {},
        "personal": [],
    }
    if skip:
        return "team" if team else "not_mine", warnings, facts
    if done:
        return "done", warnings, facts
    if why:
        return "stale", warnings, facts
    if not base or not base.files:
        return "no_base", warnings, facts
    personal = untrackable if untrack else []
    if branch:
        if not personal:
            return "pending", warnings, facts
        todo = {}  # the branch has the files: only the untrack is one more commit
    if git(repo, "status", "--porcelain"):
        return "dirty", warnings, facts
    facts |= {
        "langs": ", ".join(langs) or "no code",
        "start": (branch or base).ref,
        "todo": todo,
        "personal": personal,
        "what": ", ".join(
            [*todo, *(["untrack " + ", ".join(personal)] if personal else [])]
        ),
    }
    return ("todo" if todo or personal else "nothing"), warnings, facts


def error_text(e):
    """What git or a commit hook printed: one line in brackets, more lines as a block, else the error itself.

    The last line of a hook alone hides the cause: a failed check prints its reason first.
    """
    output = getattr(e, "stderr", None) or ""
    if isinstance(output, bytes):  # file_names() reads bytes
        output = output.decode(errors="backslashreplace")
    lines = output.strip().splitlines()
    if len(lines) < 2:
        return f" ({lines[0] if lines else e})"
    cut = len(lines) - ERROR_LINES
    if cut > 0:
        lines = [f"… {cut} earlier lines not shown", *lines[cut:]]
    return "; the last lines of the output:" + "".join(f"\n      {x}" for x in lines)


def apply_repo(repo, facts):
    """Commit the changes on our branch. Returns the end state."""
    if not git(repo, "symbolic-ref", "--short", "HEAD"):
        return "detached"
    try:
        apply_one(repo, facts["start"], facts["todo"], facts["personal"])
    except (subprocess.CalledProcessError, Refused, OSError) as e:
        facts["err"] = error_text(e)
        return "failed"
    return "committed"


def link_node_modules(repo, tree):
    """Link each ignored node_modules of the checkout into the throwaway worktree; returns the links.

    Git does not carry ignored folders, so a commit check such as `tsc` found no packages there.
    Python needs nothing: `uv run` makes its own .venv.
    """
    made = []
    for name in file_names(
        repo, "ls-files", "-z", "-oi", "--exclude-standard", "--directory"
    ):
        rel = Path(name)
        link = tree / rel
        # The parent can be missing on the default branch, or be a committed link that leaves the tree
        if (
            rel.name == "node_modules"
            and link.parent.is_dir()
            and link.parent.resolve() == link.parent
            and not os.path.lexists(link)
        ):
            try:
                link.symlink_to((Path(repo) / rel).resolve(), target_is_directory=True)
            except OSError:  # Windows without the symlink privilege
                continue  # the commit check runs without the packages and says so
            made.append(link)
    return made


def apply_one(repo, start, todo, personal):
    """One commit on top of `start`, made in a throwaway worktree; our branch moves only then.

    A switch in the user's checkout would overwrite ignored files. commit-tree would need no
    worktree, but it skips the repo's commit hooks and signing.
    """
    with tempfile.TemporaryDirectory(prefix="claude-forward-") as tmp:
        tree = Path(tmp).resolve() / "tree"
        git(repo, "worktree", "add", "-q", "--detach", str(tree), start, check=True)
        links = []
        try:
            for rel, text in todo.items():
                path = tree / rel
                # This runs outside the sandbox: a committed link would choose what it overwrites
                if path.resolve() != path:
                    raise Refused(f"{rel} is or is below a symlink, not written")
                path.parent.mkdir(parents=True, exist_ok=True)
                # open(), not write_text(newline=): that needs Python 3.10
                with open(path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(text)
            if personal:
                git(tree, "rm", "-q", "--cached", "--", *personal, check=True)
            if todo:
                git(tree, "add", "--", *todo, check=True)
            links = link_node_modules(repo, tree)  # after `add`: no link is staged
            git(tree, "commit", "-q", "-m", SUBJECT, check=True)
            new = git(tree, "rev-parse", "HEAD", check=True)
            git(repo, "branch", "-q", "-f", BRANCH, new, check=True)
        finally:
            for link in links:  # first: a removal must never reach the real packages
                link.unlink()
            git(repo, "worktree", "remove", "--force", str(tree))


def protection_line(repo, name, apply):
    """The bulk run's line for protection(), also for a team or dirty repo; '' if nothing to do."""
    try:
        todo = protection(repo)
        if todo and apply:
            write_protection(todo)
    except (Refused, OSError) as e:
        return f"  ! {name}: .git hooks and config not locked ({e})"
    if not todo:
        return ""
    if apply:
        return f"  → {name}: locked .git hooks and config in {LOCAL} (not committed)"
    return f"  → {name}: lock .git hooks and config in {LOCAL} (not committed)"


def report(root, apply=False, untrack=False):
    repos = find_repos(root)
    print(f"  ✓ scanning {shown(root).replace(shown(Path.home()), '~', 1)}")
    if not repos:
        print(f"  ✓ no repos under {shown(root)}")
    marked, list_warnings, list_read = not_mine(root, repos)
    for line in list_warnings:
        print(line)
    for repo in repos:
        name = repo_name(repo, root)
        try:
            state, warnings, facts = status(repo, root, untrack, repo in marked)
        except subprocess.CalledProcessError as e:  # one broken repo, not the whole run
            state, warnings = "failed", []
            facts = {"name": name, "err": error_text(e)}
        if line := protection_line(repo, name, apply):
            print(line)
        # Without the list, any repo can be one that must stay as it is
        if state == "todo" and apply and list_read:
            state = apply_repo(repo, facts)
        for line in [*warnings, MESSAGES[state].format(**facts)]:
            if line:
                print(line)


if __name__ == "__main__":
    untrack = "--untrack" in sys.argv
    # flags may come anywhere
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    mode = args[0] if args else "plan"
    if mode == "team":  # the setup-repo skill: team repos get only local, ignored files
        try:
            owner = sure_owner(Path(args[1] if len(args) > 1 else ".").resolve())
        except Refused as e:
            print(f"repo_setup.py team: {e}", file=sys.stderr)
            sys.exit(2)
        if owner:
            print(owner)
        sys.exit(0 if owner else 1)
    if mode in ("docs", "layout", "ci"):  # the setup-repo skill
        where = Path(args[1] if len(args) > 1 else ".").resolve()
        sys.exit(check(mode, where, [a for a in sys.argv[1:] if a.startswith("--ref")]))
    if mode == "protect":  # the setup-repo skill, for every repo, team repos too
        sys.exit(protect(Path(args[1] if len(args) > 1 else ".").resolve()))
    root = Path(args[1]).expanduser().resolve() if len(args) > 1 else Path.cwd()
    report(root, apply=mode == "apply", untrack=untrack)
