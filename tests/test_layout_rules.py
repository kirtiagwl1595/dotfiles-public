"""This repo keeps its own folder rules (claude/LAYOUT-RULES.md, D47).

It reads the working tree, tracked and new files, so it needs no commit, login or network."""

import subprocess
import sys

from hookrun import ROOT

sys.path.insert(0, str(ROOT / "claude"))
import setup_layout


def git(*args, check=True):
    return subprocess.run(
        ["git", "-C", str(ROOT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=check,
    )


def repo_files():
    out = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").stdout
    return [f for f in out.split("\0") if f and (ROOT / f).is_file()]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8", errors="replace")


def ignored(path):
    return not git("check-ignore", "-q", "--no-index", path, check=False).returncode


def test_this_repo_has_no_hard_layout_fault():
    layout = setup_layout.Layout(repo_files(), read, ignored, lambda card, paths: [])
    faults, _ = layout.check()
    assert [f"{f.name}: {f.why}" for f in faults if f.hard] == []


def test_the_rules_keep_their_sources():
    text = read("claude/LAYOUT-RULES.md")
    for url in ("https://arxiv.org/abs/2603.16021", "https://arxiv.org/abs/2602.11988"):
        assert url in text
    assert "Van Clief" in text and "McDermott" in text and "MIT" in text


def test_the_layout_rules_reach_every_entry_point():
    templates = ROOT / "claude/templates"
    for name in ("setup-repo", "new-project"):
        skill = read(f"claude/skills/{name}/SKILL.md")
        assert "${CLAUDE_PLUGIN_ROOT}/LAYOUT-RULES.md" in skill, name
    docs_map = read("claude/templates/common/docs/README.md")
    assert "`output/`" in docs_map and "docs/map/" in docs_map
    for kind in ("project", "rust-project", "other-project"):
        assert "docs/map/" in read(f"claude/templates/{kind}/AGENTS.md"), kind
    # A template there would make the doc check demand the file in every repo
    assert not [*templates.rglob("CONTEXT.md"), *templates.rglob("docs/map")]


def test_a_team_repo_changes_only_when_shared_is_typed():
    skill = read("claude/skills/setup-repo/SKILL.md")
    assert "## Shared team repo (`--shared`)" in skill and "--picked" not in skill
    assert (ROOT / "claude/evals/team-layout-needs-shared/prompt.md").is_file()
