#!/usr/bin/env python3
"""PreToolUse Bash: no commit, push or other history write on main: work on a branch, merge by PR.

A write in a loop or a block counts too. The folder of a write (`cd`, `git -C`, `--git-dir`,
`GIT_DIR`) may hold variables: those of a `for` loop with a literal list, and those of the
environment that the command does not set. A write in any other folder is blocked, because the
branch is unknown.

A command that moves or deletes main with no commit (`branch -f` and `-D`, `update-ref`, a
refspec of `fetch` or `pull`) is blocked on every branch. Scripts, aliases and shell functions
are not read: the Git hooks protect-main-refs and protect-main-push cover them where the user
installed them.

The user can opt out per repo:  git config claude.allowMain true
"""

import contextlib
import fnmatch
import itertools
import os
import re

import _git
from _common import HOME, run_guard
from guard_compound import (
    GIT_VALUE_OPTS,
    HEREDOC,
    SHELLS,
    SUBST,
    carried,
    env_words,
    git_flags,
    git_options,
    has_long,
    normalize,
    parts_of,
    program,
    program_at,
    short_options,
    words_of,
)

WRITES = ("commit", "push", "merge", "rebase", "cherry-pick", "am", "revert")
# These can move or delete a ref with no commit
REF_WRITES = ("update-ref", "branch", "fetch", "pull", "checkout", "switch", "worktree")
PROTECTED = ("main", "master")
# These change the files of a checkout: guard_live_checkout uses them
TREE_WRITES = (
    *("merge", "rebase", "cherry-pick", "am", "revert", "pull", "apply"),
    *("reset", "checkout", "switch", "stash", "clean", "restore"),
)
# A read-only form of those verbs is no write, but only as the whole command, in literal words.
# Matched on the text, not on the parsed parts: the parser loses what the shell keeps (words after
# a redirect or a #, a quoted ";", a continued line), and one lost `--apply` turns a read into a write.
WORD = r"[\w.@/][\w.@/:,+-]*"
READ_ONLY = re.compile(
    rf"git( -C (~/)?{WORD})?"
    rf"( stash (list|show)( (-p|--stat|--oneline|stash@\{{\d+\}}|{WORD}))*"
    rf"| clean (-[dxX]*n[dxX]*|--dry-run)( {WORD})*"
    rf"| apply (--check|--stat|--numstat|--summary)( {WORD})*)"
)


def git(repo, *args):
    p = _git.git(repo, *args)
    return p.stdout.strip() if p.returncode == 0 else ""


def native(path):
    """A path as this OS opens it. Git Bash writes C:\\x as /c/x; Windows Python does not
    know that form, and a path git cannot open would let the write through.
    Not norm(): that lowers the case, and Linux paths are case-sensitive."""
    # `~+`, `~-` and `~name` belong to the shell. Windows Python makes a folder next to the
    # home folder of them, which no command uses: they stay as they are, so unknown
    if os.name != "nt" or path[1:2] in ("", "/", "\\"):
        path = os.path.expanduser(path)
    m = re.match(r"/([a-zA-Z])(?=/|$)", path) if os.name == "nt" else None
    return f"{m[1]}:{path[2:] or '/'}" if m else path


# `$name`, `${name}` and the PowerShell `$env:name`; every other `$` form stays in the word
# and makes it unknown
VARIABLE = re.compile(
    r"\$(?:(?i:env):(\w+)|\{(?i:env):(\w+)\}|(\w+)|\{(\w+)\})",
)
# The cmd form, only on Windows: elsewhere a % is a plain character of a folder name
PERCENT = re.compile(r"%(\w+)%")
# What the shell still changes in a folder word: a substitution, a glob or a brace list
UNKNOWN = re.compile(r"[$`*?\[{}]")
ASSIGNS = re.compile(r"([A-Za-z_]\w*)(\[[^]]*\])?\+?=")
# `$name = x` and `$env:name = x` of PowerShell, at the start of a command
PS_ASSIGNS = re.compile(r"\$\{?(?:(?i:env):)?(\w+)\}?\s*=")
PS_REPO_ENV = re.compile(
    r"\$\{?env:(GIT_DIR|GIT_WORK_TREE)\}?\s*=\s*(.*)", re.IGNORECASE
)
# Commands that set the variables that their words name
SETTERS = {"read", "unset", "getopts", "mapfile", "readarray", "vared", "printf"}
SETTERS |= {"select", "export", "declare", "local", "typeset", "readonly", "let"}
# Shell code from elsewhere: it can set any variable
ANY_SETTERS = {"eval", "source", ".", "iex", "invoke-expression"}
# A block: a cd in it may or may not move the folder of the commands after it
OPENS, CLOSES, BRANCHES = {"if", "do", "{"}, {"fi", "done", "}"}, {"else", "elif"}
CHANGES_FOLDER = {"cd", "chdir", "set-location", "sl", "pushd", "push-location"}
PUSHES, POPS = {"pushd", "push-location"}, {"popd", "pop-location"}
MOST_FOLDERS = 64
MOST_VARIABLES = 64  # in one word
# The shell sets these itself, so the values of the hook are not the ones that count
SHELL_SETS = {"_", "OLDPWD", "SHLVL", "LINES", "COLUMNS"}
# git named by a variable or a substitution, where a command starts
GIT_BY_NAME = re.compile(
    r"""((?:^|[;&|(\n]|\b(?:do|then|else|exec|nohup|time)\b)[ \t]*"""
    r"""(?:\w+=[^\s;&|()]*[ \t]+)*)"""
    r"""(["']?)(?:\$\(\s*(?:which|command -v|type -p)\s+git\s*\)"""
    r"""|`\s*(?:which|command -v)\s+git\s*`|\$\{?GIT(?:_BIN|_CMD)?\}?)\2"""
    r"""(?=[ \t]+[-a-z$])""",
    re.MULTILINE,
)
ENV_WORD = re.compile(r"([A-Za-z_]\w*)\+?=(.*)", re.DOTALL)
# Of the variables of a command, only these name the repo of a git call
REPO_ENV = ("GIT_DIR", "GIT_WORK_TREE")
# A quoted or escaped parenthesis reads as a real one after the split into words
TEXT_PARENTHESIS = re.compile(r"""(['"])[;&|<>=()\n]*[()][;&|<>=()\n]*\1|\\[()]""")


def variables(cmd, texts, parts):
    """(values of each `for` variable with a literal list, names that the command sets in
    another way, True when it can set any name)."""
    loops, changed, anything = {}, set(re.findall(r"\$\{(\w+):?=", cmd)), False
    # From the texts: a part that only assigns (`r=x`) runs nothing and is not in `parts`
    for words in itertools.chain.from_iterable(map(words_of, texts)):
        changed.update(m[1] for w in words if (m := ASSIGNS.match(w)))
        # Only the first words: `[ "$r" = x ]` compares and sets nothing
        first = words[program_at(words) :][:2]
        if m := PS_ASSIGNS.match(" ".join(first)):
            changed.add(m[1])
    for _, norm in parts:
        head = norm[0] if norm else ""
        anything = anything or head in ANY_SETTERS
        if head in SETTERS:
            changed.update(w for w in norm[1:] if w.isidentifier())
        elif head in ("for", "foreach"):
            if norm[2:3] != ["in"]:
                changed.update(w for w in norm[1:] if w.isidentifier())
                continue
            values = loops.setdefault(norm[1], [])
            for word in norm[3:]:
                found = expand(word, loops, changed, anything, None)
                values += [None] if found is None else found
    return loops, changed, anything


def environment(name):
    """The value the shell has for a name that the command does not set, else None."""
    value = os.environ.get(name)
    # PowerShell has $HOME also when the environment has no HOME
    return HOME if value is None and name.upper() == "HOME" else value


def expand(word, loops, changed, anything, folders):
    """The values that a word can have, or None when the guard cannot know them.
    `folders`: where the shell can be, for $PWD."""
    pieces, at = [], 0
    for count, m in enumerate(VARIABLE.finditer(word)):
        scoped = m[1] or m[2]  # $env:name is never a loop variable
        name = scoped or m[3] or m[4]
        if count >= MOST_VARIABLES:
            return None
        if name == "PWD" and not scoped:  # the shell's, not the one of the hook
            values = [None] if folders is None else list(folders)
        elif anything or name in changed or (name in SHELL_SETS and not scoped):
            return None
        else:
            values = [] if scoped else list(loops.get(name, []))
            if (value := environment(name)) is not None:
                values.append(value)
        if not values or None in values:
            return None
        pieces += [[word[at : m.start()]], values]
        at = m.end()
    pieces.append([word[at:]])
    found = set()
    for combo in itertools.islice(itertools.product(*pieces), MOST_FOLDERS + 1):
        value = "".join(combo)
        if os.name == "nt":
            value = PERCENT.sub(lambda m: os.environ.get(m[1], m[0]), value)
            if PERCENT.search(value):
                return None
        value = native(value)
        if value.startswith("~") or UNKNOWN.search(value):
            return None
        found.add(value)
    return sorted(found) if len(found) <= MOST_FOLDERS else None


def join(folders, words):
    """Each folder joined with each word; None stands for a folder that is unknown."""
    found = set()
    for folder, word in itertools.product(folders, [None] if words is None else words):
        if word is None or (folder is None and not os.path.isabs(word)):
            found.add(None)
        else:
            found.add(word if folder is None else os.path.join(folder, word))
    return {None} if len(found) > MOST_FOLDERS else found


def change_folder(folders, norm, known):
    """The folders after `cd`, `pushd`, `popd` or their PowerShell names."""
    words = [w for w in norm[1:] if w == "-" or not w.startswith("-")]
    if len(words) > 1 and words[0].lower() == "/d":  # cmd: change the drive too
        words = words[1:]
    head = norm[0]
    if head in POPS or words[:1] == ["-"] or (head in PUSHES and not words):
        return {None}
    target = words[0] if words else "~"
    found = join(folders, expand(target, *known, folders))
    return {f if f is None else os.path.normpath(f) for f in found}


def prefix_env(env, raw):
    """(env of one command, folders of `env -C`) from the words before its program."""
    env, folders = dict(env), []
    it = iter(env_words(raw))
    for wrapper, w in it:
        if m := ENV_WORD.match(w):
            env[m[1]] = m[2]
        elif wrapper != "env":
            continue
        elif w in ("-i", "-", "--ignore-environment"):
            env = {}
        elif w in ("-u", "--unset"):
            env.pop(next(it, ("", ""))[1], None)
        elif w.startswith("--unset="):
            env.pop(w.removeprefix("--unset="), None)
        elif w in ("-C", "--chdir"):
            folders.append(next(it, ("", ""))[1])
        elif w.startswith("--chdir="):
            folders.append(w.partition("=")[2])
    return env, folders


def export_env(env, norm):
    """The env of the shell after `export`, `declare -x` or `unset`."""
    short = {letter for w in norm[1:] if w.startswith("-") for letter in w[1:]}
    if norm[0] in ("declare", "typeset") and "x" not in short:
        return env
    env = dict(env)
    for w in (w for w in norm[1:] if not w.startswith("-")):
        if norm[0] == "unset" or (norm[0] == "export" and "n" in short):
            env.pop(w, None)
        elif m := ENV_WORD.match(w):
            env[m[1]] = m[2]
        elif w in REPO_ENV:
            env.setdefault(w, None)  # set elsewhere in the command
    return env


def repo_options(words):
    """--git-dir and --work-tree of words that start with git."""
    i, found = 1, {}
    while i < len(words) and words[i].startswith("-"):
        name, equals, value = words[i].partition("=")
        if name in ("--git-dir", "--work-tree"):
            found[name] = value if equals else "".join(words[i + 1 : i + 2])
        i += 2 if words[i] in GIT_VALUE_OPTS else 1
    return found


def folder_of(git_dir):
    """The folder to run git in for a --git-dir. In a linked worktree and in a submodule
    .git is a file, so it is the folder around it; for any other file None (unknown)."""
    if git_dir is None or not os.path.isfile(git_dir):
        return git_dir
    folder, name = os.path.split(git_dir)
    return folder if name == ".git" else None


def repos_of(words, env, folders, known, tree):
    """The repos (None: unknown) of the git command `words`, run in `folders`.
    `tree`: also the folders whose files it changes (the work tree)."""
    for word in git_options(words)[1]:
        folders = join(folders, expand(word, *known, folders))
    options = repo_options(words)

    def named(option, variable):
        """The folders that the option or the variable names, or None with neither."""
        if option not in options and variable not in env:
            return None
        word = options.get(option, env.get(variable))
        if word is None:  # set elsewhere in the command
            return {None}
        return join(folders, expand(word, *known, folders))

    git_dir = named("--git-dir", "GIT_DIR")
    repos = folders if git_dir is None else {folder_of(f) for f in git_dir}
    if tree:
        work_tree = named("--work-tree", "GIT_WORK_TREE")
        # git takes the current folder as the work tree of a git folder
        repos = repos | (folders if work_tree is None else work_tree)
    return sorted(repos, key=str)


def names_of(verb, verbs, known, folders):
    """The verbs of `verbs` that the word after git can be; "$verb" when it cannot be read."""
    if "$" not in verb and "`" not in verb:
        return [verb] if verb in verbs else []
    values = expand(verb, *known, folders)
    return ["$verb"] if values is None else sorted(set(values) & set(verbs))


def git_word(raw, norm):
    """The words from the git word whose tail normalizes to `norm`, not the value of `sudo -u git`."""
    return next(
        raw[i:]
        for i, w in enumerate(raw)
        if program(w) == "git" and normalize(raw[i:]) == norm
    )


def in_block(raw, folders, blocks):
    """The folders after a part that opens, closes or branches a block."""
    if raw[0] in OPENS or (raw[0] == "function" and "{" in raw):
        blocks.append(folders)
    elif raw[0] in CLOSES and blocks:
        return folders | blocks.pop()
    elif raw[0] in BRANCHES and blocks:
        return folders | blocks[-1]
    return folders


def writes_in(parts, folders, verbs, known, keep):
    """(repo or None, verb, args) for each git write in `parts`, in every folder it can be,
    and each folder that the command visits. `folders`: where the shell can be at the start."""
    found, visited = [], set(folders)
    blocks, shells = [], []
    env, inherited = {}, None  # inherited: the env of a `bash -c`, for its subshell
    # The ) of a `case` pattern, and a quoted or escaped ), closes no subshell. For cmd and
    # PowerShell a parenthesis only groups
    keep = keep or any(
        norm and (norm[0] == "case" or carried(norm) is not None) for _, norm in parts
    )
    for raw, norm in parts:
        local, chdirs = prefix_env(env, raw)
        if raw == ["("]:
            shells.append((folders, env))
            env, inherited = env if inherited is None else inherited, None
        elif raw == [")"]:
            if shells:
                outer, outer_env = shells.pop()
                if keep:  # the subshell can go on: a repo that it changed is unknown
                    folders = outer | folders
                    changed = (n for n in REPO_ENV if env.get(n) != outer_env.get(n))
                    env = {**outer_env, **dict.fromkeys(changed)}
                else:
                    folders, env = outer, outer_env
        else:
            folders = in_block(raw, folders, blocks)
        head = norm[0] if norm else ""
        if (head in SHELLS and "-c" in norm) or (norm and carried(norm) is not None):
            inherited = local
        if m := PS_REPO_ENV.match(" ".join(raw[program_at(raw) :][:3])):
            env = {**env, m[1].upper(): m[2] or None}
        elif head in CHANGES_FOLDER or head in POPS:
            folders = change_folder(folders, norm, known)
            visited |= folders
        elif head in ("export", "declare", "typeset", "unset"):
            env = export_env(env, norm)
        elif head == "git" and len(norm) > 1:
            names = names_of(norm[1], verbs, known, folders)
            if not names:
                continue
            here = folders
            for word in chdirs:
                here = join(here, expand(word, *known, here))
            words = git_word(raw, norm)
            targets = repos_of(words, local, here, known, verbs is TREE_WRITES)
            found += [(target, name, norm[2:]) for target in targets for name in names]
    return found, visited


def git_writes(cmd, cwd, verbs=WRITES, tool="Bash"):
    """(repo, verb, args) for each git subcommand in `verbs`, following cd and git -C.
    repo is None when the guard cannot know it.

    guard_live_checkout passes more verbs (reset, switch...); here they would block `git switch -c`
    on main, which is the documented way to start a branch. A verb that the guard cannot read is
    "$verb"."""
    cmd = GIT_BY_NAME.sub(r"\1git", cmd)
    if READ_ONLY.fullmatch(cmd):
        return []
    texts = []
    parts = parts_of(cmd, texts=texts, scopes=True)
    known = variables(cmd, texts, parts)
    keep = tool == "PowerShell" or bool(TEXT_PARENTHESIS.search(cmd))
    found, visited = writes_in(parts, {cwd}, verbs, known, keep)
    # An unquoted $(...) splits the command around it: `git -C $(pwd) merge` loses `merge`.
    # Read it a second time with a variable in its place
    masked, bodies = HEREDOC.sub("\n", cmd), []

    def mask(m):
        bodies.append(m[1] or m[2] or "")
        return "$__substituted"

    # As deep as parts_of goes: each round reads the whole command again
    for _ in range(4):
        if not SUBST.search(masked):
            break
        masked = SUBST.sub(mask, masked)
    if bodies:
        with contextlib.suppress(ValueError):  # then the first read stands
            again = parts_of(masked, scopes=True)
            more, seen = writes_in(again, {cwd}, verbs, known, keep)
            found, visited = found + more, visited | seen
    # A substitution runs where its command stands: check it in each folder of the command
    for body in bodies:
        with contextlib.suppress(ValueError):
            inside = parts_of(body, scopes=True)
            found += writes_in(inside, visited, verbs, known, keep)[0]
    return found


def pushes_other_branches(args):
    """True when the push names branches and none of them is main/master/HEAD."""
    words = [w for w in args if not w.startswith("-")]
    refs = [
        w.split(":")[-1].removeprefix("refs/heads/") for w in words[1:]
    ]  # words[0] is the remote
    return bool(refs) and not {"main", "master", "HEAD"} & set(refs)


def rebases_other_branch(args):
    """True for `git rebase [--onto new] old <branch>`: git checks out <branch> first."""
    words = [w for w in args if not w.startswith("-")]
    need = 3 if "--onto" in args else 2
    return len(words) >= need and words[-1] not in ("main", "master")


def allowed(repo, kind, args):
    if kind == "commit" and repo and not git(repo, "rev-parse", "--verify", "HEAD"):
        return True  # first commit of a new repo (new-project skill) goes on main
    if kind == "push" and pushes_other_branches(args):
        return True  # a named branch, e.g. `git push -u origin chore/x` from main
    if kind == "rebase" and rebases_other_branch(args):
        return True
    return "--abort" in args


# ── main moved or deleted with no commit ────────────────────────────────────
def operands(args, valued=()):
    """The words that are no option and no value of an option in `valued`."""
    return [
        w
        for before, w in zip(["", *args], args)
        if not w.startswith("-") and before not in valued
    ]


def exists(repo, name):
    """True for a local branch, and when the repo is unknown."""
    ref = f"refs/heads/{name}"
    return repo is None or bool(git(repo, "rev-parse", "--verify", "--quiet", ref))


def current(repo):
    return git(repo, "symbolic-ref", "--short", "HEAD") if repo else ""


def protected(ref):
    """main or master when `ref` (a name, a full ref or a pattern) is or matches it."""
    ref = ref.removeprefix("refs/heads/").removeprefix("heads/")
    for name in PROTECTED:
        full = f"refs/heads/{name}" if ref.startswith("refs/") else name
        if fnmatch.fnmatchcase(full, ref):
            return name
    return None


def synced(source, name):
    """True when `source` is what the remote has: the Git hook allows that too."""
    return source in (f"origin/{name}", f"refs/remotes/origin/{name}")


def moved_by_rename(repo, words):
    """`git branch -m [old] new`, blocked before it runs: Git can remove `old` before it asks
    its hook about `new`."""
    old, new = words[:2] if len(words) > 1 else (current(repo), words[0])
    if old == new:
        return None
    if new in PROTECTED and exists(repo, new):
        return new
    return old if old in PROTECTED and exists(repo, old) else None


def moved_by_branch(repo, args):
    short, long = git_flags(args, "u")
    words = operands(args, ("-u", "--set-upstream-to"))
    if not words:
        return None
    delete = "d" in short or has_long(long, "--delete", 5)
    force = "f" in short or has_long(long, "--force", 6)
    if "D" in short or delete:
        return next((w for w in words if w in PROTECTED), None)
    if short & {"m", "M"} or has_long(long, "--move", 4):
        return moved_by_rename(repo, words)
    if short & {"c", "C"} or has_long(long, "--copy", 4):
        new = words[-1]
    elif force:
        new = words[0]
        if synced("".join(words[1:2]), new):
            return None
    else:
        return None
    return new if new in PROTECTED and exists(repo, new) else None


def moved_by_update_ref(repo, args):
    words = operands(args, ("-m",))
    if not words:
        return None
    ref = words[0]
    if ref == "HEAD" and "--no-deref" not in args:
        ref = f"refs/heads/{current(repo)}"
    name = ref.removeprefix("refs/heads/")
    if not ref.startswith("refs/heads/") or name not in PROTECTED:
        return None
    if "-d" in args:
        return name
    moves = not synced("".join(words[1:2]), name) and exists(repo, name)
    return name if moves else None


def moved_by_switch(repo, verb, args):
    """`git checkout -B <name> [start]` and `git switch -C <name> [start]`."""
    create, force = ("-b", "-B") if verb == "checkout" else ("-c", "-C")
    words = []
    for i, w in enumerate(args):
        if w == "--":
            words += args[i:]
            break
        if verb == "switch" and w.startswith("--force-create"):
            words += [force, *filter(None, [w.partition("=")[2]])]
        else:
            words += short_options(w, (create, force))
    if force not in words:
        return None
    at = words.index(force)
    name, rest = "".join(words[at + 1 : at + 2]), words[at + 2 :]
    start = next(iter(operands(rest)), "")
    if name not in PROTECTED or synced(start, name):
        return None
    stays = not start and name == current(repo)
    return name if not stays and exists(repo, name) else None


def moved_by_worktree(repo, args):
    """`git worktree add -B <name> <path> [start]` resets <name>."""
    if args[:1] != ["add"]:
        return None
    words = [part for w in args[1:] for part in short_options(w, ("-b", "-B"))]
    if "-B" not in words:
        return None
    at = words.index("-B")
    name = "".join(words[at + 1 : at + 2])
    paths = operands(words[:at] + words[at + 2 :], ("--reason",))
    if name not in PROTECTED or synced("".join(paths[1:2]), name):
        return None
    return name if exists(repo, name) else None


def moved_by_fetch(repo, args):
    """A refspec `source:main` of fetch or pull, unless both sides are the same branch of a
    named remote: that only brings the local branch up to the remote one."""
    valued = (
        "--depth",
        "--deepen",
        "-j",
        "--jobs",
        "-o",
        "--server-option",
        "-s",
        "-X",
    )
    words = operands(args, (*valued, "--strategy", "--strategy-option", "--refmap"))
    for spec in words[1:]:
        source, _, target = spec.lstrip("+").partition(":")
        name = protected(target) if target else None
        if not name or not exists(repo, name):
            continue
        # A path or a URL can be any repo, also this one
        if protected(source) != name or not re.fullmatch(r"[\w-]+", words[0]):
            return name
    return None


def moved_main(repo, verb, args):
    """main or master when the command moves or deletes it with no commit, else None.
    Not a push: a settings rule asks before each push."""
    if verb == "branch":
        return moved_by_branch(repo, args)
    if verb == "update-ref":
        return moved_by_update_ref(repo, args)
    if verb in ("checkout", "switch"):
        return moved_by_switch(repo, verb, args)
    if verb == "worktree":
        return moved_by_worktree(repo, args)
    return moved_by_fetch(repo, args) if verb in ("fetch", "pull") else None


def opted_out(repo):
    return git(repo, "config", "--get", "claude.allowMain") == "true"


def shown(repo):
    return repo.replace("\\", "/")


# Claude cannot set the opt-out itself (guard_compound)
OPT_OUT = (
    "Only the user can allow main in this repo, with: git config claude.allowMain true"
)
MOVES_MAIN = (
    "Blocked: git {verb} would change '{name}' in {repo} without a PR. "
    "Push your branch and open a PR (gh pr create). " + OPT_OUT
)
UNKNOWN_FOLDER = (
    "Blocked: the guard cannot know in which repo this git {kind} runs, so it cannot "
    "check the branch.\nWrite one repo in each command, with its path in plain words:\n"
    "  git -C <path> {kind} ...\n"
    "A `for` loop with a literal list of folders also works."
)


def check(data):
    cmd = data.get("tool_input", {}).get("command", "")
    try:
        cwd, tool = data.get("cwd") or os.getcwd(), data.get("tool_name", "")
        writes = git_writes(cmd, cwd, (*WRITES, *REF_WRITES), tool)
    except ValueError:
        return None  # guard_compound judges a command it cannot split
    branches = {}
    for repo, kind, args in writes:
        history = kind in WRITES or kind == "$verb"
        if repo is None:
            unread = history and not allowed(None, kind, args)
            if unread or moved_main(None, kind, args):
                return "block", UNKNOWN_FOLDER.format(kind=kind)
            continue
        if history:
            if repo not in branches:
                branches[repo] = current(repo)
            branch = branches[repo]
            if not (
                branch not in PROTECTED or opted_out(repo) or allowed(repo, kind, args)
            ):
                why = (
                    f"Blocked: git {kind} on '{branch}' in {shown(repo)}. Work on a branch "
                    "instead:\n  git switch -c feature/<short-name>\n"
                    f"then commit there and open a PR (gh pr create). {OPT_OUT}"
                )
                return "block", why
        name = moved_main(repo, kind, args)
        if name and not opted_out(repo):
            return "block", MOVES_MAIN.format(verb=kind, name=name, repo=shown(repo))
    return None


if __name__ == "__main__":
    run_guard(check)
