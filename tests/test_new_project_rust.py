"""The new-project skill keeps Python as the default and builds a Rust project when asked."""

import re

from hookrun import ROOT

CLAUDE = ROOT / "claude"


def read(rel):
    return (CLAUDE / rel).read_text(encoding="utf-8")


SKILL = read("skills/new-project/SKILL.md")
RULES = read("rules/rust.md")
RUST = CLAUDE / "templates/rust-project"


def test_python_is_the_default_and_rust_is_on_request():
    assert "The language is Python" in SKILL
    assert "only when the user asks for Rust" in SKILL
    assert "uv init" in SKILL and "cargo init" in SKILL
    assert "Python data project by default" in SKILL.split("---")[1]
    # the Rust commands come after the Python path
    assert SKILL.index("uv init") < SKILL.index("cargo init")


def test_skill_says_that_the_first_cargo_download_asks():
    assert "crates.io" in SKILL and "outside the sandbox" in SKILL


def test_skill_runs_the_rust_gates():
    for command in ("cargo fmt", "cargo clippy", "-D warnings", "cargo test"):
        assert command in SKILL, command
    assert "pre-commit" in SKILL


def test_rust_template_exists():
    for name in ("AGENTS.md", ".pre-commit-config.yaml", "src/main.rs"):
        assert (RUST / name).is_file(), name


def test_main_rs_has_the_crate_root_attributes_of_the_rust_rules():
    main = read("templates/rust-project/src/main.rs")
    for line in ("#![forbid(unsafe_code)]", "unwrap_used"):
        assert line in main and line in RULES
    assert "#[test]" in main
    assert not re.search(r"\.(unwrap|expect)\(", main)


def test_release_profile_follows_the_rust_rules():
    profile = read("templates/cargo-release-profile.toml")
    assert "[profile.release]" in profile
    for line in ("strip = true", "lto = true", "codegen-units = 1", 'panic = "abort"'):
        assert line in profile, line


def test_pre_commit_config_and_agents_md_run_the_same_checks():
    config = read("templates/rust-project/.pre-commit-config.yaml")
    agents = read("templates/rust-project/AGENTS.md")
    for command in ("cargo fmt --check", "cargo clippy", "cargo test"):
        assert command in config and command in agents, command
    assert "gitleaks" in config and "detect-private-key" in config
    assert "Cargo.lock" in agents and "docs/README.md" in agents


def test_the_rules_load_only_for_rust_files():
    head = RULES.split("---")[1]
    assert '"**/*.rs"' in head and '"**/Cargo.toml"' in head
