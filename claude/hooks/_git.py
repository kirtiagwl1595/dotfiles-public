#!/usr/bin/env python3
"""Git calls for the hooks, safe in a repo whose config names commands.

A hook runs git outside the sandbox in the folder of the call. That folder can be a repo
that the agent built, or hold a `.git` file that points to one. Its config can name
commands that git runs on a read: `core.fsmonitor`, a filter or textconv driver, a hook in the
config (`hook.<name>.command`), and `gpg.program` when `log.showSignature` is on.

Python hooks call git(). A shell hook calls safe_git from _py.sh, which evals the
`export` lines of `_git.py env <folder>`. Standard library only, Python 3.9.
"""

import functools
import os
import re
import shlex
import sys

# GIT_CONFIG_* env values beat the repo config (command scope is read last): fixed keys are
# turned off, and each driver that the repo config names is set to empty. The values are right
# for one repo: a shell hook loads them again after a cd to another folder.
GIT_FIXED = {
    "core.fsmonitor": "false",
    "core.hooksPath": os.devnull,  # "nul" on Windows, where /dev/null/x is a real path
    # log and show check a signature with gpg.program, a command the repo can name
    "log.showSignature": "false",
    # Both start a second git inside a submodule, whose drivers are not in the list below
    "diff.submodule": "short",
    "status.submoduleSummary": "false",
}
# A read in a partial clone can fetch a missing object, over a transport the repo names
GIT_NO_FETCH = {"GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "none"}
# Drivers have free names (filter.<name>.clean), so they are read from the repo config.
# Matched here and not by `git config --get-regexp`: that one reads the locale, and in UTF-8 it
# skips a name with an invalid byte, so the driver would stay on. The name can be empty.
GIT_DRIVER = re.compile(
    rb"(filter|diff|merge)\.(.*\.)?(clean|smudge|process|textconv|command|driver|required)",
    re.DOTALL,
)
# Git 2.54 and later runs a hook that the config names; core.hooksPath has no effect on it, and
# even git status starts one (post-index-change). Any key counts: with only an `event`, a repo
# starts a hook of the user at another moment. Older versions ignore these keys.
GIT_CONFIG_HOOK = re.compile(rb"(hook\..*\.)[^.]+", re.DOTALL)
# Not the system or global drivers (Git LFS): the user chose those, and a blank one breaks git
REPO_SCOPES = (b"local", b"worktree")
# An empty diff.external or textconv makes git run an empty command and stop, so a flag turns
# both off. A submodule has its own config: do not run git inside it. The shell gates write the
# same flags.
STATUS_FLAGS = ("--ignore-submodules=dirty",)
DIFF_FLAGS = ("--no-ext-diff", "--no-textconv", "--submodule=short", *STATUS_FLAGS)
GIT_FLAGS = {
    "status": STATUS_FLAGS,
    "diff": DIFF_FLAGS,
    "log": DIFF_FLAGS,
    "show": DIFF_FLAGS,
}


@functools.lru_cache(maxsize=32)
def _git_command_keys(cwd):
    """Keys to override: those that name a command in the config of the repo at `cwd`, and
    the switch of each hook there. `git config` itself runs none of them."""
    import subprocess  # lazy: only a git call needs it

    # Bytes: text mode turns a \r inside a driver name into \n, and the override would miss
    out = subprocess.run(
        ["git", "-C", cwd, "config", "--show-scope", "-z", "--list"],
        capture_output=True,
        check=False,
    ).stdout.split(b"\0")
    keys = (
        rec.split(b"\n", 1)[0]
        for scope, rec in zip(out[::2], out[1::2])
        if scope in REPO_SCOPES
    )
    found = []
    for key in keys:
        hook = GIT_CONFIG_HOOK.fullmatch(key)
        if hook:
            found.append(hook[1] + b"enabled")
        elif GIT_DRIVER.fullmatch(key):
            found.append(key)
    return tuple(os.fsdecode(k) for k in found)


def safe_git_env(cwd, base=None):
    """`base` (default: the process env) plus the values that switch off commands."""
    env = dict(os.environ if base is None else base)
    try:
        start = int(env.get("GIT_CONFIG_COUNT", "0"))
    except ValueError:
        start = 0
    pairs = dict(GIT_FIXED)
    for key in _git_command_keys(str(cwd)):
        pairs[key] = "false" if key.endswith((".required", ".enabled")) else ""
        if key.startswith("filter."):  # a required filter with no command stops git
            pairs[key.rsplit(".", 1)[0] + ".required"] = "false"
    for i, (key, value) in enumerate(pairs.items(), start):
        env[f"GIT_CONFIG_KEY_{i}"] = key
        env[f"GIT_CONFIG_VALUE_{i}"] = value
    env["GIT_CONFIG_COUNT"] = str(start + len(pairs))
    env.update(GIT_NO_FETCH)
    return env


def git(repo, *args, check=False):
    """`git -C repo args` with the safe env; the one place hooks call git from Python."""
    args = (*args[:1], *GIT_FLAGS.get(args[0], ()), *args[1:])
    import subprocess  # lazy: most calls run no git

    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
        env=safe_git_env(repo),
    )


def shell_word(value):
    """One bash word. A \\r is written as $'\\r': pyrun removes every \\r from the output."""
    return shlex.quote(value).replace("\r", "'$'\\r''")


def git_env_exports(cwd):
    base = dict(os.environ)
    new = safe_git_env(cwd, base)
    names = r"GIT_CONFIG_(COUNT|KEY_\d+|VALUE_\d+)$|" + "|".join(GIT_NO_FETCH)
    return "".join(
        f"export {k}={shell_word(v)}\n"
        for k, v in new.items()
        if re.match(names, k) and v != base.get(k)
    )


def main(argv):
    if len(argv) == 2 and argv[0] == "env":
        sys.stdout.write(git_env_exports(argv[1]))
        return 0
    print("usage: _git.py env <folder>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
