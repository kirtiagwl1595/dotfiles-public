"""Does each `uses: owner/repo@ref` of one repo exist on GitHub? (the setup-repo skill)

A tag that does not exist (`@v10` where only `v10.4.0` does) stops a workflow before its first
step. Workflow files can come from anyone, and so can the config of the repo that holds them.
Read only. Standard library only, Python 3.9+. Start it through the plugin's Python launcher:

  bash "${CLAUDE_PLUGIN_ROOT}/hooks/py.sh" ../check_actions.py REPO

Exit: 0 all exist (a commit SHA is not looked up), 1 a ref does not exist, 2 bad input, or a
ref could not be checked and none is missing.
"""

import os
import re
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

# Appended, not first: a module in hooks/ must never shadow the stdlib
sys.path.append(str(Path(__file__).resolve().parent / "hooks"))
from _git import git

BASE = "https://github.com"
GIT = "git"
TIMEOUT = 20  # seconds for one lookup
PARALLEL = 6
MAX_REPOS = 100
MAX_BYTES = 1_000_000
# sslbackend: Git for Windows names the Windows certificate store in its system config
NETWORK_KEYS = r"^http\.(proxy|proxyauthmethod|sslcainfo|sslbackend)$"

# `uses:` as a key at the start of a line, with or without the `-` of a list item
KEY = re.compile(r"""^\s*(?:-\s+)?(["']?)uses\1\s*:(?:\s+(.*))?$""")
# A step or job written in braces, and each `uses:` inside it
FLOW = re.compile(r"""^\s*(?:(?:-|[\w-]+:)\s*)?(?:\[\s*)?\{""")
FLOW_USES = re.compile(r"""[{,]\s*["']?uses["']?\s*:\s*("[^"]*"|'[^']*'|[^,}\]\s]+)""")
# The start of a `|` or `>` block: its lines are a script or a text, not keys
BLOCK = re.compile(r"""^(\s*(?:-\s+)?)(?=\S)(?:[^#]*?:\s+|)[|>][0-9+-]*\s*(?:#.*)?$""")

OWNER = r"[A-Za-z0-9][A-Za-z0-9_-]*"
REPO = r"(?!\.\.?[/@])[A-Za-z0-9._-]+"
ACTION = re.compile(
    rf"(?P<owner>{OWNER})/(?P<repo>{REPO})(?P<path>(?:/[A-Za-z0-9._-]+)*)"
    r"@(?P<ref>(?!.*\.\.)[A-Za-z0-9_][A-Za-z0-9._+/-]*)"
)
SHA = re.compile(r"[0-9a-fA-F]{40}")
VERSION = re.compile(r"v?\d+(?:\.\d+)*")


def shown(text):
    """Text from a file or a server, safe to print on one line."""
    clean = "".join(c if c.isprintable() else "?" for c in text)
    return clean if len(clean) <= 150 else clean[:147] + "..."


def scalar(rest):
    """The value after `uses:` without its quotes or comment; None for a form not read here."""
    rest = rest.strip()
    if rest[:1] in ('"', "'"):
        end = rest.find(rest[0], 1)
        return rest[1:end] if end > 0 else None
    words = rest.split()
    if not words or words[0][0] in "|>&*#{[":
        return None
    return words[0]


def uses(text):
    """(line number, value or None) for each `uses:` key of one YAML file."""
    block = None  # the column of the key that opened a `|` or `>` block
    for number, line in enumerate(text.split("\n"), 1):
        bare = line.strip()
        if block is not None:
            if not bare or len(line) - len(line.lstrip()) > block:
                continue
            block = None
        if not bare or bare.startswith("#"):
            continue
        key = KEY.match(line)
        if key:
            yield number, scalar(key[2] or "")
        elif FLOW.match(line):
            for value in FLOW_USES.findall(line):
                yield number, scalar(value)
        opened = BLOCK.match(line)
        if opened:
            block = len(opened[1])


def is_workflow(name):
    path = PurePosixPath(name)
    if path.name in ("action.yml", "action.yaml"):
        return True
    return str(path.parent) == ".github/workflows" and path.suffix in (".yml", ".yaml")


def read_file(top, name):
    """(text, None), or (None, why it was not read)."""
    path = top / name
    # A tracked link can lead to any file of this computer
    if path.resolve() != path:
        return None, "a link"
    # A pipe would block the open
    if not path.is_file():
        return None, "not a file"
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError as e:
        return None, e.strerror or "not readable"
    if len(data) > MAX_BYTES:
        return None, "too large"
    return data.decode("utf-8", errors="replace"), None


def collect(top, names):
    """({value: its places}, [(place, why not checked)]) of the tracked workflow files."""
    found, skipped = {}, []
    for name in filter(is_workflow, names):
        # A tracked file that is deleted here has nothing to check
        if not os.path.lexists(top / name):
            continue
        text, why = read_file(top, name)
        if why:
            skipped.append((name, f"file not read: {why}"))
            continue
        for number, value in uses(text):
            place = f"{name}:{number}"
            if value is None:
                skipped.append((place, "this form of `uses:` is not read"))
            elif not value.startswith(("./", "../", "docker://")):
                found.setdefault(value, []).append(place)
    return found, skipped


def network_settings():
    """How this computer reaches the network: the only settings of the user that a lookup keeps.

    Without them git cannot pass a proxy that asks for a login, such as the one of the Claude
    Code sandbox. Read outside every repo (cwd "/", no GIT_DIR).
    """
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")}
    out = subprocess.run(
        # `path` writes out a leading ~, because the lookup has another HOME
        ["git", "config", "-z", "--type=path", "--get-regexp", NETWORK_KEYS],
        cwd="/",
        env=env,
        capture_output=True,
        check=False,
    ).stdout.decode("utf-8", errors="surrogateescape")
    # -z gives "key\nvalue" entries
    return [entry.partition("\n")[::2] for entry in out.split("\0") if entry]


def lookup_env(base):
    """An env with no login or prompt, and no config of a repo."""
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_") or k == "GIT_SSL_CAINFO"
    }
    env.update(
        HOME=os.devnull,  # no ~/.netrc
        USERPROFILE=os.devnull,  # the same folder on Windows
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_TERMINAL_PROMPT="0",
        GIT_ASKPASS="",
        SSH_ASKPASS="",
        GIT_ALLOW_PROTOCOL="https" if base.startswith("https://") else "file",
        LC_ALL="C",  # why_failed() reads the messages
    )
    settings = network_settings()
    # In the env, not in the command: a proxy URL can hold a password
    for i, (key, value) in enumerate(settings):
        env[f"GIT_CONFIG_KEY_{i}"] = key
        env[f"GIT_CONFIG_VALUE_{i}"] = value
    env["GIT_CONFIG_COUNT"] = str(len(settings))
    return env


def why_failed(stderr):
    text = stderr.lower()
    # GitHub asks for a login for a private repo and for one that does not exist
    if "terminal prompts disabled" in text or "not found" in text:
        return "repository not found, or it is private"
    if "could not resolve" in text or "failed to connect" in text:
        return "no network"
    lines = [x for x in stderr.splitlines() if x.strip()]
    return shown(lines[-1].removeprefix("fatal: ")) if lines else "git failed"


def end_tree(process):
    """End git and the helper that it starts for https."""
    if os.name == "nt":  # no process groups to signal there
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)],
            capture_output=True,
            check=False,
        )
        process.kill()
    else:
        os.killpg(process.pid, signal.SIGKILL)


def remote_refs(base, owner, repo):
    """({"tags": set, "heads": set}, None), or (None, why the repo could not be asked).

    The ref of a workflow is not part of the command: all tags and branches are listed.
    """
    url = f"{base}/{owner}/{repo}"
    try:
        # cwd "/" is in no repo, so no repo config is read. Its own session, so that a
        # timeout also ends the helper that git starts for https (Windows ignores the flag)
        process = subprocess.Popen(
            [GIT, "-c", "credential.helper=", "ls-remote", "--tags", "--heads", url],
            cwd="/",
            env=lookup_env(base),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
    except OSError as e:
        return None, f"git did not start: {e.strerror}"
    try:
        out, err = process.communicate(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        end_tree(process)
        process.communicate()
        return None, f"timeout after {TIMEOUT} s"
    if process.returncode:
        return None, why_failed(err.decode("utf-8", errors="replace"))
    refs = {"tags": set(), "heads": set()}
    for line in out.decode("utf-8", errors="replace").splitlines():
        parts = line.partition("\t")[2].split("/", 2)
        if len(parts) == 3 and parts[1] in refs:
            refs[parts[1]].add(parts[2].removesuffix("^{}"))
    return refs, None


def newest_match(ref, tags):
    """The highest release tag below `ref`: v10 → v10.4.0. None if there is none."""
    below = [t for t in tags if t.startswith(f"{ref}.") and VERSION.fullmatch(t)]
    return max(
        below, key=lambda t: [int(n) for n in re.findall(r"\d+", t)], default=None
    )


def verdict(action, refs, why):
    """(state, text) for one reference whose repo was asked."""
    if refs is None:
        return "unchecked", f"not checked: {why}"
    ref = action["ref"]
    hint = action["owner"].lower() not in ("actions", "github")
    for kind, prefix, moves in (
        ("tags", "refs/tags/", "a tag can move"),
        ("heads", "refs/heads/", "a branch moves"),
    ):
        if ref.removeprefix(prefix) in refs[kind]:
            return "ok", f"exists ({moves}: pin the commit SHA)" if hint else "exists"
    newest = newest_match(ref, refs["tags"])
    suggestion = f"; newest matching tag: {shown(newest)}" if newest else ""
    return "missing", f"the ref does not exist{suggestion}"


def ask(base, actions):
    """{(owner, repo): answer of remote_refs} for the references that need a lookup."""
    repos = dict.fromkeys(
        (a["owner"], a["repo"])
        for a in actions
        if a is not None and not SHA.fullmatch(a["ref"])
    )
    asked = list(repos)[:MAX_REPOS]
    with ThreadPoolExecutor(PARALLEL) as pool:
        answers = dict(zip(asked, pool.map(lambda r: remote_refs(base, *r), asked)))
    over = (None, f"more than {MAX_REPOS} repositories")
    return {r: answers.get(r, over) for r in repos}


def results(found, base):
    """(state, value, text, places) for each reference."""
    actions = {value: ACTION.fullmatch(value) for value in found}
    answers = ask(base, actions.values())
    for value, places in found.items():
        action = actions[value]
        if action is None:
            state, text = "unchecked", "not checked: not a valid action reference"
        elif SHA.fullmatch(action["ref"]):
            state, text = "ok", "pinned to a commit, not checked for existence"
        else:
            state, text = verdict(action, *answers[action["owner"], action["repo"]])
        yield state, value, text, places


def tracked(path):
    """(top folder, tracked names) of the checkout at `path`, or None."""
    if not path.is_dir():
        return None
    top = git(path, "rev-parse", "--show-toplevel")
    if top.returncode:
        return None
    top = Path(top.stdout.rstrip("\n")).resolve()
    listed = git(top, "ls-files", "-z")
    if listed.returncode:
        return None
    return top, sorted(n for n in listed.stdout.split("\0") if n)


def main(argv, base=BASE):
    if len(argv) != 1 or argv[0].startswith("-"):
        print("usage: check_actions.py REPO", file=sys.stderr)
        return 2
    repo = tracked(Path(argv[0]).expanduser())
    if repo is None:
        print(f"check_actions.py: {shown(argv[0])}: no git checkout", file=sys.stderr)
        return 2
    found, skipped = collect(*repo)
    states = set()
    for state, value, text, places in results(found, base):
        states.add(state)
        if state == "ok":
            print(f"  ✓ {shown(value)}: {text}")
        else:
            print(f"  ! {shown(value)}: {text} ({', '.join(map(shown, places))})")
    for place, why in skipped:
        states.add("unchecked")
        print(f"  ! {shown(place)}: not checked: {why}")
    if not states:
        print("  ✓ no actions from other repos to check")
    return 1 if "missing" in states else 2 if "unchecked" in states else 0


if __name__ == "__main__":
    # A locale that is not UTF-8 must not end in a traceback at the first ✓
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main(sys.argv[1:]))
