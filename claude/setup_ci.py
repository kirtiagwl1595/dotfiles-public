"""The local CI of a repo: the files that scaffold.py adds, and what repo_setup.py checks (D48).

`scripts/ci-local.sh` has 2 parts: the list of checks, which each repo owns, and the engine below
it, which is the same everywhere. A server job calls the same script, so there is one list.
It only reads what the caller gives it. Standard library only, Python 3.9+.
"""

import json
import re
from pathlib import Path, PurePosixPath
from typing import NamedTuple

CI = Path(__file__).resolve().parent / "templates/ci"
SCRIPT = "scripts/ci-local.sh"
# A team repo without a shared CI: your own copy, which the global gitignore keeps out of Git
LOCAL_SCRIPT = ".claude/ci-local.sh"
CONFIG = ".pre-commit-config.yaml"
ATTRIBUTES = ".gitattributes"
# Git for Windows can check out a script with CRLF, and bash then reads each \r as a character
LF_RULE = "*.sh text eol=lf"
SERVERS = {"github": ".github/workflows/ci.yml", "gitlab": ".gitlab-ci.yml"}
MARK = "# >>> ci-local engine"
# What the Python list runs, beside a uv.lock
PYTHON_TOOLS = ("ruff", "pytest", "pytest-xdist")
# The npm scripts that are checks, in the order of the list. `npm init` writes a test that fails
NPM = ("lint", "typecheck", "test", "build")
NPM_STUB = "no test specified"
PROJECT = {
    *("pyproject.toml", "setup.py", "Cargo.toml", "package.json", "go.mod"),
    *("pom.xml", "build.gradle", "build.gradle.kts", "Package.swift", "Gemfile"),
}


class Fault(NamedTuple):
    name: str
    why: str
    hard: bool = True


def engine(text):
    """The part of a script that must be the same everywhere, or None for another script."""
    text = text.replace("\r\n", "\n")
    at = text.find(MARK)
    return None if at < 0 else text[at:].strip()


def npm_checks(package):
    """One command for each check that package.json has."""
    try:
        scripts = json.loads(package).get("scripts") or {}
    except (ValueError, AttributeError):
        return []
    return [
        f"npm run --silent {name}"
        for name in NPM
        if name in scripts and NPM_STUB not in str(scripts[name])
    ]


def script(kind, package="", local=False):
    """The text of ci-local.sh for this language."""
    name = kind if (CI / f"checks-{kind}.sh").is_file() else "other"
    head = (CI / f"checks-{name}.sh").read_text(encoding="utf-8")
    if kind == "node" and (checks := npm_checks(package)):
        lines = "".join(f'  "{check}"\n' for check in checks)
        head = head.replace("CHECKS=(\n", f"CHECKS=(\n{lines}")
    if local:
        head = head.replace(
            "The Git hook in .pre-commit-config.yaml runs it.",
            "Your own copy, not in Git: no hook runs it.",
        ).replace(SCRIPT, LOCAL_SCRIPT)
    return f"{head}\n{(CI / 'engine.sh').read_text(encoding='utf-8')}"


def hook():
    """The block for .pre-commit-config.yaml."""
    return (CI / "hook.yaml").read_text(encoding="utf-8")


def keeps_lf(attributes):
    """True if this text of .gitattributes gives every shell script the line end LF."""
    rules = (line.split() for line in attributes.splitlines())
    return any(r[0] in ("*", "*.sh") and "eol=lf" in r[1:] for r in rules if r)


def python_gaps(project, locked):
    """What the Python list needs and the project lacks, by the text of pyproject.toml."""
    gaps = [
        tool
        for tool in PYTHON_TOOLS
        if not re.search(rf"""["']{tool}(?![\w.-])""", project)
    ]
    return gaps + ([] if locked else ["uv.lock"])


def list_of(text):
    """The commands in CHECKS, or None when there is no such list."""
    found = re.search(r"^CHECKS=\((.*?)^\)", text, re.MULTILINE | re.DOTALL)
    if not found:
        return None
    lines = (line.strip() for line in found.group(1).splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def has_checks(files):
    """True for a repo with a project or a test: there is something to run."""
    return any(
        PurePosixPath(f).name in PROJECT
        or re.fullmatch(
            r"test_.+\.py|.+_test\.py|.+\.test\.[jt]sx?", PurePosixPath(f).name
        )
        for f in files
    )


def script_faults(name, text):
    """What one ci-local.sh needs."""
    mine = engine(text)
    if mine is None:
        return [Fault(name, "not made from the template, so it is not compared", False)]
    faults = []
    if mine != (CI / "engine.sh").read_text(encoding="utf-8").strip():
        faults.append(
            Fault(name, "an older engine: copy the part below the list again")
        )
    checks = list_of(text)
    if not checks:
        faults.append(Fault(name, "the list CHECKS is empty"))
    elif any("pytest" in c and not re.search(r"\s-n[ =]?\w", c) for c in checks):
        why = "pytest runs one test at a time: correct only if that is faster here"
        faults.append(Fault(name, why, False))
    return faults


def stages(config):
    """The Git hooks that start ci-local.sh, by the text of .pre-commit-config.yaml."""
    blocks = re.split(r"^\s*- (?=(?:id|repo):)", config, flags=re.MULTILINE)
    block = next((b for b in blocks if re.search(r"entry:.*ci-local\.sh", b)), None)
    if block is None:
        return []
    own = re.search(r"^\s*stages:\s*\[([^]]*)\]", block, re.MULTILINE)
    default = re.search(r"^default_stages:\s*\[([^]]*)\]", config, re.MULTILINE)
    named = own or default
    names = re.split(r"[,\s]+", named.group(1).strip()) if named else ["pre-commit"]
    return [n for n in names if n in ("pre-commit", "pre-push")]


def check(files, read, installed, remote):
    """The faults and hints of the local CI in one repo of your own.

    `read` gives the text of a file in `files`. `installed(stage)` says if pre-commit has that
    Git hook in this clone. `remote`: there is an origin to push to.
    """
    if not has_checks(files):
        return []
    if SCRIPT not in files:
        return [Fault(SCRIPT, "missing")]
    faults = script_faults(SCRIPT, read(SCRIPT))
    found = stages(read(CONFIG)) if CONFIG in files else []
    if not found:
        # A hint: the owner can run the script by hand, or have it run on a server
        faults.append(Fault(CONFIG, "no hook runs scripts/ci-local.sh", False))
    if not keeps_lf(read(ATTRIBUTES) if ATTRIBUTES in files else ""):
        why = f"add `{LF_RULE}`: with CRLF on Windows, bash cannot run the script"
        faults.append(Fault(ATTRIBUTES, why, False))
    if found == ["pre-push"] and not remote:
        why = "it runs on a push, but there is no remote: use stages: [pre-commit]"
        # Only a hint: a new project can get its remote later
        faults.append(Fault(CONFIG, why, False))
    faults += [
        Fault(
            f"{stage} hook",
            "not installed in this clone: run `uvx pre-commit install --allow-missing-config`",
        )
        for stage in found
        if not installed(stage)
    ]
    return faults
