"""Every plugin agent: the rules name only agents that exist, and a read-only agent cannot write or run commands."""

import re

import pytest
from hookrun import ROOT

CLAUDE = ROOT / "claude"
AGENTS = sorted((CLAUDE / "agents").glob("*.md"))
RULES = sorted(CLAUDE.glob("CLAUDE*.md"))
READ_TOOLS = {"Read", "Grep", "Glob"}


def frontmatter(text):
    block = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL).group(1)
    pairs = (line.split(":", 1) for line in block.splitlines())
    return {k.strip(): v.strip() for k, v in pairs}


def plugin_names():
    """What `safe-lean:<name>` can point at: an agent or a skill."""
    skills = {p.parent.name for p in (CLAUDE / "skills").glob("*/SKILL.md")}
    return skills | {p.stem for p in AGENTS}


@pytest.mark.parametrize("path", RULES, ids=lambda p: p.name)
def test_rules_name_only_agents_and_skills_that_exist(path):
    named = set(re.findall(r"safe-lean:([a-z-]+)", path.read_text(encoding="utf-8")))
    assert named <= plugin_names()


def test_second_opinion_is_an_agent():
    assert "second-opinion" in {p.stem for p in AGENTS}


@pytest.mark.parametrize("path", AGENTS, ids=lambda p: p.stem)
def test_an_agent_that_says_read_only_has_only_read_tools(path):
    meta = frontmatter(path.read_text(encoding="utf-8"))
    assert meta["name"] == path.stem
    # No `tools` line gives an agent every tool
    tools = {t.strip() for t in meta["tools"].split(",")}
    if "read-only" in meta["description"].lower():
        assert tools <= READ_TOOLS
