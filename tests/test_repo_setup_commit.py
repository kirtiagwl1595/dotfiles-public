"""repo_setup.py apply: the commit checks of the repo find its packages, their output is shown,
and a repo with rules for Claude only is told so."""

import subprocess
import sys

import pytest
from hookrun import IDENTITY, ROOT, env_for

SCRIPT = ROOT / "claude" / "repo_setup.py"
BRANCH = "chore/claude-forward"


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        env=env_for(**IDENTITY),
    ).stdout


def make_repo(path, files, hook=None):
    path.mkdir(parents=True)
    for rel, text in files.items():
        (path / rel).parent.mkdir(parents=True, exist_ok=True)
        (path / rel).write_text(text, encoding="utf-8")
    git(path, "init", "-q", "-b", "main")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "init")
    if hook:
        script = path / ".git/hooks/pre-commit"
        script.write_bytes(b"#!/bin/sh\n" + hook.encode())
        script.chmod(0o755)


def apply(repo):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "apply", str(repo)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        env=env_for(**IDENTITY, PYTHONUTF8="1"),
    ).stdout


@pytest.mark.skipif(
    sys.platform == "win32", reason="a symlink needs a privilege on Windows"
)
def test_a_commit_check_finds_node_modules_and_leaves_them_alone(tmp_path):
    repo = tmp_path / "web"
    make_repo(
        repo,
        {"package.json": "{}\n", "app/package.json": "{}\n", ".gitignore": "dist/\n"},
        hook="test -f node_modules/dep.js && test -f app/node_modules/dep.js\n",
    )
    (repo / ".git/info/exclude").write_text("node_modules/\n", encoding="utf-8")
    for folder in ("node_modules", "app/node_modules"):
        (repo / folder).mkdir()
        (repo / folder / "dep.js").write_text("x\n", encoding="utf-8")
    out = apply(repo)
    assert "committed on" in out, out
    # the throwaway worktree is gone, the packages are not, and no link was committed
    assert (repo / "node_modules/dep.js").is_file()
    assert (repo / "app/node_modules/dep.js").is_file()
    assert "node_modules" not in git(repo, "ls-tree", "-r", "--name-only", BRANCH)
    assert len(git(repo, "worktree", "list").splitlines()) == 1


def test_the_output_of_a_failed_commit_check_is_shown(tmp_path):
    repo = tmp_path / "r"
    make_repo(
        repo, {"app.py": "x = 1\n"}, hook="echo the-cause\necho summary\nexit 1\n"
    )
    out = apply(repo)
    assert "failed, nothing changed; the last lines of the output:" in out
    assert "\n      the-cause\n      summary" in out


def test_long_output_is_cut_and_says_so(tmp_path):
    repo = tmp_path / "r"
    loop = "i=1\nwhile [ $i -le 40 ]; do echo line-$i; i=$((i+1)); done\nexit 1\n"
    make_repo(repo, {"app.py": "x = 1\n"}, hook=loop)
    out = apply(repo)
    assert "10 earlier lines not shown" in out
    assert "line-40" in out and "line-10\n" not in out


@pytest.mark.parametrize(
    "files, note",
    [
        ({}, "no CLAUDE.md"),
        ({"CLAUDE.md": "# c\n"}, "no AGENTS.md"),
        ({"CLAUDE.md": "@AGENTS.md\n", "AGENTS.md": "# a\n"}, None),
    ],
    ids=["neither", "claude-only", "both"],
)
def test_the_note_names_the_rules_file_that_is_missing(tmp_path, files, note):
    repo = tmp_path / "r"
    make_repo(repo, {"app.py": "x = 1\n", **files})
    out = apply(repo)
    if note:
        assert note in out and "/setup-repo" in out
    else:
        assert "/setup-repo" not in out
