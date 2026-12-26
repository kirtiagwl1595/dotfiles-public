"""Skills, agents and plugins that were removed: no shipped file still sends Claude to one.

Hooks and docs have their own tests; this covers the skills, agents, plugins, templates, evals,
rules and the scripts that the skills call.
"""

import pytest
from hookrun import ROOT

CLAUDE = ROOT / "claude"
REMOVED = (
    "loop-engineer",
    "loop-approve",
    "loop-audit",
    "loop-diagnoser",
    "loop-log-reader",
    "loop-reviewer",
    "step-back",
    "slop-audit",
    "addy-picks",
    "templates/loop",
    "loopctl",
)
FOLDERS = (
    "skills",
    "agents",
    "plugins",
    "templates",
    "evals",
    "rules",
    ".claude-plugin",
)
SCRIPTS = ("repo_setup.py", "scaffold.py", "forge.sh", "LESSON-STYLE.md")


def shipped():
    found = [CLAUDE / name for name in SCRIPTS]
    for folder in FOLDERS:
        found += [p for p in (CLAUDE / folder).rglob("*") if p.is_file()]
    # anthropic-skills is an unmodified upstream copy
    return [
        p
        for p in found
        if "anthropic-skills" not in p.parts
        and "__pycache__" not in p.parts
        and "results" not in p.relative_to(CLAUDE).parts  # eval output, ignored
    ]


@pytest.mark.parametrize("name", REMOVED)
def test_no_shipped_file_names_it(name):
    hits = [
        p.relative_to(ROOT).as_posix()
        for p in shipped()
        if name in p.as_posix().removeprefix(ROOT.as_posix())
        or name in p.read_bytes().decode("utf-8", errors="ignore")
    ]
    assert not hits
