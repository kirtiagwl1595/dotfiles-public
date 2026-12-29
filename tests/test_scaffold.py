"""scaffold.py gives every new project one standard that every AI coding tool reads, in any language."""

import json
import os
import re
import shutil
import subprocess
import sys

import pytest
from hookrun import ROOT, can_symlink, env_for

sys.path.insert(0, str(ROOT / "claude"))
import scaffold

SCRIPT = ROOT / "claude" / "scaffold.py"
ALLOW = ".claude/settings.json"
COMMON = {
    "CLAUDE.md",
    ".gemini/settings.json",
    "README.md",
    "ARCHITECTURE.md",
    "docs/README.md",
    "docs/design.md",
    "docs/decisions.md",
    "docs/backlog.md",
    ".github/pull_request_template.md",
}
PRIVATE = {
    "docs/threat-model.md",
    "tests/fixtures/README.md",
    "data/raw/.gitignore",
}
# Words that tie the rules to one tool or to one machine: another tool cannot follow them
ONE_TOOL = re.compile(
    r"claude|codex|gemini|gpt|cursor|copilot|~/|mattpocock|\bskills?\b|^@",
    re.MULTILINE | re.IGNORECASE,
)


def run(*args):
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env_for(PYTHONUTF8="1"),
        check=False,
    )


def files(root):
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def read(path):
    return path.read_text(encoding="utf-8")


@pytest.fixture(
    params=[(k, p) for k in ("python", "rust", "other") for p in (False, True)],
    ids=lambda p: f"{p[0]}-private" if p[1] else p[0],
)
def project(request, tmp_path):
    kind, private = request.param
    root = tmp_path / "churn-model"
    result = run(kind, root, *(["--private"] if private else []))
    assert result.returncode == 0, result.stderr
    return root, kind, private


def test_project_gets_the_standard_files(project):
    root, kind, private = project
    have = files(root)
    assert COMMON | {"AGENTS.md", ".pre-commit-config.yaml"} <= have
    assert ("tests/test_docs.py" in have) == (kind == "python")
    assert ("src/main.rs" in have) == (kind == "rust")
    assert (".gitignore" in have) == (kind == "other")  # cargo and uv write their own
    assert ("docs/threat-model.md" in have) == private
    assert not private or have >= PRIVATE


def test_every_tool_reads_agents_md(project):
    root, _, _ = project
    assert read(root / "CLAUDE.md").splitlines()[0] == "@AGENTS.md"
    gemini = json.loads(read(root / ".gemini/settings.json"))
    # The list replaces the default name: without GEMINI.md, a file that a user has is ignored
    assert gemini["context"]["fileName"] == ["AGENTS.md", "GEMINI.md"]
    agents = read(root / "AGENTS.md")
    assert not ONE_TOOL.search(agents), ONE_TOOL.search(agents)
    # A tool with no support for AGENTS.md still opens the README
    text = read(root / "README.md")
    assert "(AGENTS.md)" in text and not ONE_TOOL.search(text)
    assert len(agents.encode("utf-8")) < 32 * 1024  # Codex stops reading there
    assert "same commit" in agents


def test_agents_md_names_only_files_that_exist(project):
    root, _, private = project
    section = read(root / "AGENTS.md").split("## Read when you need it")[1]
    links = re.findall(r"`([\w./-]+\.md)`", section)
    want = {"docs/design.md", "docs/decisions.md", "docs/backlog.md"}
    assert want | {"ARCHITECTURE.md"} <= set(links)
    assert not [x for x in links if not (root / x).is_file()]
    assert ("docs/threat-model.md" in links) == private


def test_no_placeholder_is_left_and_line_ends_are_lf(project):
    root, _, _ = project
    for name in files(root):
        data = (root / name).read_bytes()
        assert b"\r" not in data and b"<name>" not in data, name
        assert b"<!-- if" not in data, name
    assert read(root / "AGENTS.md").startswith("# churn-model\n")


def test_docs_map_names_no_missing_test(project):
    root, kind, _ = project
    assert ("tests/test_docs.py" in read(root / "docs/README.md")) == (kind == "python")


def test_pre_commit_blocks_data_files_only_in_a_private_project(project):
    root, _, private = project
    config = read(root / ".pre-commit-config.yaml")
    assert ("id: no-data-files" in config) == private
    if not private:
        return
    block = config.split("id: no-data-files")[1]
    blocked = re.compile(re.search(r"files: '(.+)'", block).group(1))
    allowed = re.compile(re.search(r"exclude: '(.+)'", block).group(1))

    def rejects(path):
        return bool(blocked.search(path)) and not allowed.search(path)

    for path in ("data/x.txt", "customers.csv", "a/b.XLSX", "x.sqlite", "o.parquet"):
        assert rejects(path), path
    # Raw run output can hold private text in any format (D47)
    for path in ("output/a.md", "evals/output/run.txt", "evals/output/x/.gitignore"):
        assert rejects(path), path
    for path in (
        "tests/fixtures/customers.csv",
        "data/raw/.gitignore",
        "evals/cases.jsonl",
        "src/data.py",
        "src/data/load.py",
        "evals/output/.gitignore",
        "src/output.py",
        "src/throughput/a.py",
    ):
        assert not rejects(path), path


@pytest.mark.parametrize("args", [(), ("--private",), ("--existing",)])
def test_evals_come_only_when_they_are_asked_for(tmp_path, args):
    """A folder with no job is a wrong sign for the next reader (D47)."""
    plain, evals = tmp_path / "plain", tmp_path / "evals"
    assert run("python", plain, *args).returncode == 0
    assert run("python", evals, "--evals", *args).returncode == 0
    extra = files(evals) - files(plain)
    assert extra == {"evals/cases.jsonl", "evals/test_evals.py"}
    if "--existing" not in args:
        assert "eval" not in read(plain / "AGENTS.md")
        assert "`evals/cases.jsonl`" in read(evals / "AGENTS.md")


def test_evals_are_python_only(tmp_path):
    result = run("rust", tmp_path, "--evals")
    assert result.returncode == 2 and "python" in result.stderr
    assert not files(tmp_path)


def test_the_backlog_alone_has_no_dead_link(tmp_path):
    """A repo without the standard docs gets this one file (D40), so it can link to none."""
    result = run("other", tmp_path, "--existing", "--only", "docs/backlog.md")
    assert result.returncode == 0, result.stderr
    text = read(tmp_path / "docs/backlog.md")
    links = re.findall(r"\]\((?!https?:|#)([^)#]+)", text)
    assert not [x for x in links if not (tmp_path / "docs" / x).is_file()]


def test_a_second_run_changes_nothing(project):
    root, kind, private = project
    before = {n: (root / n).read_bytes() for n in files(root)}
    again = run(kind, root, *(["--private"] if private else []))
    assert again.returncode == 0 and "+ " not in again.stdout
    assert "no-data-files" not in again.stderr
    assert {n: (root / n).read_bytes() for n in files(root)} == before


def test_an_existing_file_is_kept_and_named(tmp_path):
    (tmp_path / "AGENTS.md").write_bytes(b"mine\n")
    (tmp_path / ".pre-commit-config.yaml").write_bytes(b"repos: []\n")
    result = run("python", tmp_path, "--private")
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "AGENTS.md").read_bytes() == b"mine\n"
    assert (tmp_path / ".pre-commit-config.yaml").read_bytes() == b"repos: []\n"
    assert "= AGENTS.md" in result.stdout and "+ ARCHITECTURE.md" in result.stdout
    # The data check is not in the kept config: say so, or the user thinks it is on
    assert "no-data-files" in result.stderr


def test_the_checks_are_not_on_until_they_are_installed(project):
    root, kind, _ = project
    assert "uvx pre-commit install" in run(kind, root).stdout
    text = read(root / "AGENTS.md")
    line = next(x for x in text.splitlines() if "uvx pre-commit install" in x)
    assert "`uv`" in line and "`gitleaks`" in line  # another machine may lack them


def test_an_empty_file_is_filled(tmp_path):
    (tmp_path / "README.md").touch()  # `uv init` leaves one
    assert "+ README.md" in run("python", tmp_path).stdout
    assert "AGENTS.md" in read(tmp_path / "README.md")


@pytest.mark.parametrize("windows", [False, True], ids=["posix", "windows"])
@pytest.mark.parametrize("existing", [False, True], ids=["new", "existing"])
def test_native_windows_gets_no_bash_allow_rules(tmp_path, capsys, windows, existing):
    """There is no sandbox on native Windows: an allow rule would run commands with no question."""
    argv = ["python", str(tmp_path), *(["--existing"] if existing else [])]
    scaffold.main(argv, windows=windows)
    capsys.readouterr()
    assert (tmp_path / ALLOW).exists() == (not windows and not existing)
    # Only that file differs: the standard itself is the same on every system
    assert (tmp_path / "docs/README.md").is_file()
    for kind in scaffold.KINDS:
        assert ALLOW not in scaffold.wanted(kind, True, existing, windows=True)


def test_the_platform_is_read_from_the_machine_by_default(tmp_path):
    assert run("python", tmp_path).returncode == 0
    assert (tmp_path / ALLOW).exists() == (os.name != "nt")


@pytest.mark.parametrize("link", ["docs", "AGENTS.md"])
def test_a_link_out_of_the_project_is_not_followed(tmp_path, link):
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "p"
    root.mkdir()
    if sys.platform == "win32" and link == "docs":
        import _winapi

        _winapi.CreateJunction(str(outside), str(root / link))  # needs no right
    elif can_symlink(tmp_path):
        (root / link).symlink_to(outside / ("new.md" if "." in link else ""))
    else:
        pytest.skip("this user may not make symlinks")
    result = run("python", root)
    assert result.returncode == 2 and link in result.stderr
    assert not files(outside)


@pytest.mark.parametrize("private", [False, True], ids=["normal", "private"])
@pytest.mark.parametrize("kind", ["python", "rust", "other"])
def test_existing_repo_gets_the_common_files_and_the_checks(tmp_path, kind, private):
    result = run(kind, tmp_path, "--existing", *(["--private"] if private else []))
    assert result.returncode == 0, result.stderr
    want = (COMMON - {"CLAUDE.md"}) | {".pre-commit-config.yaml"}
    want |= {"tests/test_docs.py"} if kind == "python" else set()
    assert files(tmp_path) == want | (PRIVATE if private else set())
    assert "AGENTS.md" in result.stderr  # the script cannot know this repo's commands
    config = read(tmp_path / ".pre-commit-config.yaml")
    assert "gitleaks" in config  # the threat model says so
    assert ("no-data-files" in config) == private
    # Old code may not pass a test run or a lint yet: that must not block each commit
    assert "pytest" not in config and "cargo" not in config


@pytest.mark.parametrize("args", [[], ["--existing"], ["--private"]])
def test_check_prints_the_real_report_and_writes_nothing(tmp_path, args):
    root = tmp_path / "p"
    check = run("python", root, "--check", *args)
    assert check.returncode == 0, check.stderr
    assert not root.exists()
    real = run("python", root, *args)
    reported = [x for x in real.stdout.splitlines() if x.startswith(("  +", "  ="))]
    assert check.stdout.splitlines() == reported


@pytest.mark.parametrize(
    "args", [(), ("cobol", "x"), ("python",), ("python", "x", "--what")]
)
def test_bad_input_gets_a_message_and_exit_2(tmp_path, monkeypatch, args):
    monkeypatch.chdir(tmp_path)
    result = run(*args)
    assert result.returncode == 2
    assert result.stderr and "Traceback" not in result.stderr
    assert not files(tmp_path)


def project_tests(root, *paths):
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    return subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", *paths],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env_for(PYTHONUTF8="1"),
        check=False,
    )


@pytest.mark.parametrize("private", [False, True], ids=["normal", "private"])
def test_a_python_project_passes_its_own_tests(tmp_path, private):
    root = tmp_path / "churn-model"
    assert run("python", root, *(["--private"] if private else [])).returncode == 0
    (root / "main.py").touch()  # `uv init` writes it, and AGENTS.md names it
    result = project_tests(root, "tests")
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(not shutil.which("cargo"), reason="no cargo")
def test_a_rust_project_passes_its_own_tests(tmp_path):
    root = tmp_path / "churn-model"
    assert run("rust", root).returncode == 0
    (root / "Cargo.toml").write_text(
        '[package]\nname = "churn-model"\nversion = "0.1.0"\nedition = "2021"\n'
        + read(ROOT / "claude/templates/cargo-release-profile.toml"),
        encoding="utf-8",
    )
    cargo = ["cargo", "test", "--offline", "--quiet"]
    result = subprocess.run(
        cargo,
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env_for(CARGO_TARGET_DIR=str(tmp_path / "target")),
        check=False,
    )
    # A rustup shim with no toolchain cannot build anything here: not the template's fault
    if "rustup" in result.stderr and "toolchain" in result.stderr:
        pytest.skip("cargo has no toolchain here")
    assert result.returncode == 0, result.stderr


def doc_tests(tmp_path, added):
    root = tmp_path / "churn-model"
    assert run("python", root).returncode == 0
    (root / "main.py").touch()
    for name, text in added.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        old = read(path) if path.exists() else ""
        path.write_text(old + text, encoding="utf-8")
    return project_tests(root, "tests/test_docs.py")


CONTEXT = """# evals: score the answers

## Inputs
- Reference (every run): `data/cases.md`
- Working (this run): `../collect/output/pages.md`

## Outputs
- `output/score.md`: the raw answers.
"""


@pytest.mark.parametrize(
    "added, ok",
    [
        (
            {
                "docs/backlog.md": "\nOn 2026-01-02 add `src/export.py`,\n"
                "then `uv run python -m export`.\n"
            },
            True,
        ),
        (
            {
                "docs/sub/backlog.md": "On 2026-01-02.\n",
                "docs/README.md": "\n[Sub](sub/)\n",
            },
            False,
        ),
        ({"scores/data/cases.md": "one\n", "scores/CONTEXT.md": CONTEXT}, True),
        ({"scores/CONTEXT.md": CONTEXT}, False),
        ({"scores/output/score.md": "It read `src/gone.py`.\n"}, True),
        (
            {
                "docs/map/README.md": "[graph](graph.md)\n",
                "docs/map/graph.md": "Files: `main.py`\n",
            },
            True,
        ),
    ],
    ids=["backlog", "other-backlog", "context", "context-gone", "output", "map"],
)
def test_the_doc_rules_of_a_new_project(tmp_path, added, ok):
    result = doc_tests(tmp_path, added)
    assert (result.returncode == 0) == ok, result.stdout + result.stderr


def test_the_skills_use_the_script():
    for name in ("new-project", "setup-repo"):
        skill = read(ROOT / "claude/skills" / name / "SKILL.md")
        assert "../scaffold.py" in skill and "cp -R" not in skill, name
    new = read(ROOT / "claude/skills/new-project/SKILL.md")
    assert "private data" in new and "Local or remote" in new


def test_existing_repos_are_offered_the_standard():
    skill = read(ROOT / "claude/skills/setup-repo/SKILL.md")
    assert "--existing" in skill and "AGENTS.md" in skill
    assert "uvx pre-commit install" in skill  # the checks are off until then
    # Claude skips the team's AGENTS.md once a CLAUDE.local.md exists, unless it is imported
    team = skill.split("**Team repo?**")[1].split("\n1. ")[0]
    assert "@AGENTS.md" in team
