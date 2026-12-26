#!/usr/bin/env python3
"""Git calls for the hooks, safe in a repo whose config names commands.

A hook runs git outside the sandbox in the folder of the call. That folder can be a repo
that the agent built, or hold a `.git` file that points to one. Its config can name
commands that git runs on a read: `core.fsmonitor`, a filter or textconv driver, and
`gpg.program` when `log.showSignature` is on.

Python hooks call git(). A shell hook calls safe_git from _py.sh, which evals the
`export` lines of `_git.py env <folder>`. Standard library only, Python 3.9.
"""

import functools
import os
import re
import shlex
import sys

# GIT_CONFIG_* env values beat the repo config (command scope is read last): fixed keys are
# turned off, and each driver that the repo config names is set to empty. `diff.external`
# cannot be unset that way (an empty value makes git run an empty command), so a hook diff
# gets --no-ext-diff.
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
# skips a name with an invalid byte, so the driver would stay on.
GIT_DRIVER = re.compile(
    rb"(filter|diff|merge)\..+\.(clean|smudge|process|textconv|command|driver)",
    re.DOTALL,
)
# Not the system or global drivers (Git LFS): the user chose those, and a blank one breaks git
REPO_SCOPES = (b"local", b"worktree")


@functools.lru_cache(maxsize=32)
def _git_driver_keys(cwd):
    """Keys in the config of the repo at `cwd` that name a command. `git config` runs none."""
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
    return tuple(os.fsdecode(k) for k in keys if GIT_DRIVER.fullmatch(k))


def safe_git_env(cwd, base=None):
    """`base` (default: the process env) plus the values that switch off commands."""
    env = dict(os.environ if base is None else base)
    try:
        start = int(env.get("GIT_CONFIG_COUNT", "0"))
    except ValueError:
        start = 0
    pairs = dict(GIT_FIXED)
    for key in _git_driver_keys(str(cwd)):
        pairs[key] = ""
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
    if args[:1] in (("diff",), ("log",), ("show",)):
        args = (args[0], "--no-ext-diff", *args[1:])
    if args[:1] in (("diff",), ("status",)):
        # A submodule has its own config: do not run git inside it
        args = (args[0], "--ignore-submodules=dirty", *args[1:])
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
