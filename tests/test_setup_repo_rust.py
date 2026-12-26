"""The setup-repo skill offers the opt-in path to Rust, and writes it only on a yes."""

import re

from hookrun import ROOT

SKILL = (ROOT / "claude/skills/setup-repo/SKILL.md").read_text(encoding="utf-8")


def rust_step():
    """The skill text from the Rust opt-in heading to the next numbered step."""
    m = re.search(
        r"^\s*\d*\.?\s*\*\*Rust opt-in.*?(?=^\d+\. |\Z)",
        SKILL,
        re.DOTALL | re.MULTILINE,
    )
    assert m, "setup-repo has no 'Rust opt-in' step"
    return m.group(0)


def test_rust_option_names_the_three_paths():
    text = rust_step().lower()
    for path in ("pyo3", "maturin", "entry point", "full rewrite"):
        assert path in text, path


def test_rust_option_keeps_data_science_in_python_and_points_to_the_rules():
    text = rust_step()
    assert "data science" in text.lower() and "ML" in text and "Python" in text
    assert "rules/rust.md" in text
    assert (ROOT / "claude/rules/rust.md").is_file()


def test_rust_option_is_written_only_on_a_yes():
    text = rust_step().lower()
    assert "only on a yes" in text and "never write it on your own" in text


def test_team_repo_gets_the_rust_section_only_in_claude_local():
    text = rust_step()
    assert "Team repo" in text and "CLAUDE.local.md" in text
    assert "tracked CLAUDE.md" in text
