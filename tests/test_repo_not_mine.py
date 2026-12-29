"""repo_setup.py: the list of repos that are not yours (D41), and the Python permissions only
for a Python project (D42)."""

import json
import os
import subprocess
import sys

import pytest
from hookrun import IDENTITY, ROOT, can_symlink, env_for

sys.path.insert(0, str(ROOT / "claude"))
import repo_setup

SCRIPT = ROOT / "claude" / "repo_setup.py"
BRANCH = "chore/claude-forward"
LIST = "~/.config/claude/not-mine.txt"
NOT_MINE = "  ✓ {}: not yours to set up, skipped (listed in " + LIST + ")"


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout.strip()


def commit_all(repo, files):
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", "work")


def make_repo(path, files):
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    commit_all(path, files)


def committed(repo, path):
    p = subprocess.run(
        ["git", "-C", str(repo), "show", f"{BRANCH}:{path}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return p.stdout if p.returncode == 0 else None


@pytest.fixture
def repos(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("FORGE_GIT_USER", "me")
    for name, value in IDENTITY.items():
        monkeypatch.setenv(name, value)
    root = home / "git"
    make_repo(root / "py-proj", {"pyproject.toml": '[project]\nname = "p"\n'})
    make_repo(root / "r-proj", {"analysis.Rmd": "# hi\n"})
    return root


def lines(repos, mode, where=None, *flags):
    p = subprocess.run(
        [sys.executable, "-B", str(SCRIPT), mode, str(where or repos), *flags],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        env=env_for(PYTHONUTF8="1"),
    )
    return p.stdout.replace(repos.as_posix(), "ROOT").splitlines()


def line_of(out, name):
    """The end state line of one repo."""
    starts = tuple(f"  {mark} {name}{end}" for mark in "✓→!" for end in (":", " "))
    return [x for x in out if x.startswith(starts) and "are tracked" not in x]


def list_file(repos):
    path = repos.parent / ".config/claude/not-mine.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def mark(repos, content):
    path = list_file(repos)
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    return path


def no_warning(out):
    return not [x for x in out if LIST + ":" in x]


# ── repos marked "not yours to set up" ──────────────────────────────────────
def test_a_marked_repo_gets_no_note_no_branch_and_no_commit(repos):
    copy = repos / "copy"
    make_repo(copy, {"app.py": "x = 1\n", ".env": "K=1\n"})
    # Invalid JSON or a dirty tree must not matter: nothing is judged here
    make_repo(repos / "broken", {".claude/settings.json": "{"})
    make_repo(repos / "dirty", {"a.py": "x = 1\n"})
    (repos / "dirty/a.py").write_text("x = 2\n", encoding="utf-8")
    # A byte order mark, as Windows editors write it
    mark(repos, f"\ufeff# copies\n\n  ~/git/copy/  \n{repos}/broken\n~/git/dirty\n")
    for mode, flags in (("plan", ()), ("apply", ()), ("apply", ("--untrack",))):
        out = lines(repos, mode, None, *flags)
        for name in ("copy", "broken", "dirty"):
            assert line_of(out, name) == [NOT_MINE.format(name)]
        assert [x for x in out if "copy: personal/secret files are tracked: .env" in x]
        assert not [x for x in out if "To untrack" in x]  # no run would commit there
        assert no_warning(out)
    assert git(copy, "for-each-ref", "--format=%(refname)") == "refs/heads/main"
    assert committed(repos / "py-proj", ".gitignore")  # the others are set up


def test_a_direct_call_still_works_for_a_marked_repo(repos):
    mark(repos, "~/git/py-proj\n~/git/no-such-repo\n")
    out = lines(repos, "plan", repos / "py-proj")
    assert line_of(out, "py-proj")[0].startswith("  → py-proj [python]")
    assert not [x for x in out if "no-such-repo" in x]  # the list is for the bulk run
    assert "  ! CLAUDE.md: missing" in lines(repos, "docs", repos / "py-proj")


def test_a_mark_holds_through_a_link_and_for_a_worktree_of_the_repo(repos):
    if not can_symlink(repos.parent):
        pytest.skip("this user may not make symlinks")
    (repos.parent / "alias").symlink_to(repos / "py-proj", target_is_directory=True)
    git(repos / "r-proj", "worktree", "add", "-q", str(repos / "r-side"))
    mark(repos, "~/alias\n~/git/r-proj\n")
    out = lines(repos, "apply")
    for name in ("py-proj", "r-proj", "r-side"):
        assert line_of(out, name) == [NOT_MINE.format(name)]
    assert committed(repos / "r-proj", ".gitignore") is None
    assert no_warning(out)


@pytest.mark.parametrize("where", ["git", "elsewhere"])
def test_a_listed_worktree_marks_the_repo_that_it_belongs_to(repos, where):
    side = repos.parent / where / "r-side"
    git(repos / "r-proj", "worktree", "add", "-q", str(side))
    mark(repos, f"{side}\n")
    out = lines(repos, "apply")
    assert line_of(out, "r-proj") == [NOT_MINE.format("r-proj")]
    assert committed(repos / "r-proj", ".gitignore") is None
    assert no_warning(out)


def test_a_mark_covers_each_repo_inside_the_listed_folder(repos):
    for name in ("copy", "copy/sub", "group/one", "copy-2"):
        make_repo(repos / name, {"app.py": "x = 1\n"})
    mark(repos, "~/git/copy\n~/git/group\n")
    out = lines(repos, "apply")
    for name in ("copy", "copy/sub", "group/one"):
        assert NOT_MINE.format(name) in out
        assert committed(repos / name, ".gitignore") is None
    assert committed(repos / "copy-2", ".gitignore")  # the same start of the name only
    assert no_warning(out)


def test_a_valid_entry_outside_the_scanned_folder_gets_no_warning(repos):
    other = repos.parent / "work"
    make_repo(other / "job", {"app.py": "x = 1\n"})
    mark(repos, "~/git/py-proj\n~/work/gone\n")
    warned = [x for x in lines(repos, "plan", other) if LIST + ":" in x]
    assert len(warned) == 1 and "~/work/gone" in warned[0]


@pytest.mark.parametrize(
    "entry", ["~/git/py-porj", "~/git/_external/theirs", "py-proj"]
)
def test_a_listed_path_that_is_no_scanned_repo_gets_a_warning(repos, entry):
    mark(repos, entry + "\n")
    out = lines(repos, "plan")
    assert out[1] == (
        f"  ! {LIST}: {entry} is no repo below ~/git, so this mark has no effect"
    )
    assert line_of(out, "py-proj")[0].startswith("  → py-proj [python]")


def not_utf8(repos):
    mark(repos, b"~/git/py-proj\n\xff\n")


def a_folder(repos):
    list_file(repos).mkdir()


def a_dead_link(repos):
    if not can_symlink(repos.parent):
        pytest.skip("this user may not make symlinks")
    list_file(repos).symlink_to(repos / "gone")


@pytest.mark.parametrize("build", [not_utf8, a_folder, a_dead_link])
def test_a_list_that_cannot_be_read_stops_every_commit(repos, build):
    make_repo(repos / "leaky", {"app.py": "x = 1\n", ".env": "K=1\n"})
    build(repos)
    for mode, flags in (("plan", ()), ("apply", ()), ("apply", ("--untrack",))):
        out = lines(repos, mode, None, *flags)
        assert out[1].startswith(f"  ! {LIST}: cannot be read (")
        assert out[1].endswith(
            "so no setup is committed in this run (fix the file, then run again)"
        )
        assert [x for x in out if "leaky: personal/secret files are tracked" in x]
    for name in ("py-proj", "r-proj", "leaky"):
        assert committed(repos / name, ".gitignore") is None


# ── which repo gets the Python permissions ──────────────────────────────────
CARGO = {"Cargo.toml": '[package]\nname = "c"\n', "src/main.rs": "fn main() {}\n"}
HELPER = {"scripts/check.py": "x = 1\n"}
PYPROJECT = '[project]\nname = "p"\n'


@pytest.mark.parametrize(
    "files, python_project",
    [
        # Python helps a project of another language
        (CARGO | HELPER, False),
        (CARGO | HELPER | {"web/package.json": "{}\n"}, False),
        ({"package.json": "{}\n"} | HELPER, False),
        ({"go.mod": "module m\n"} | HELPER, False),
        ({"pom.xml": "<project/>\n"} | HELPER, False),
        ({"CMakeLists.txt": "project(p)\n"} | HELPER, False),
        (CARGO | {"notes.ipynb": "{}\n"}, False),
        # Python has its own project file next to the other language
        (CARGO | HELPER | {"pyproject.toml": PYPROJECT}, True),
        (CARGO | {"python/pyproject.toml": PYPROJECT, "python/p.py": ""}, True),
        (CARGO | HELPER | {"requirements.txt": "x\n"}, True),
        (CARGO | HELPER | {"tools/requirements-dev.txt": "x\n"}, True),
        ({"package.json": "{}\n", "requirements/base.txt": "x\n"} | HELPER, True),
        ({"package.json": "{}\n", "setup.py": ""}, True),
        (CARGO | HELPER | {"Pipfile": ""}, True),
        (CARGO | HELPER | {"environment.yml": "name: e\n"}, True),
        # No project of another language: loose scripts and notebooks
        (HELPER, True),
        ({"week1/a.ipynb": "{}\n"}, True),
        (HELPER | {"analysis.R": "1\n"}, True),
        # A project file in a subfolder says what a part is, not what the repo is
        (HELPER | {"viz/package.json": "{}\n"}, True),
    ],
)
def test_python_permissions_need_a_python_project(files, python_project):
    got = repo_setup.permitted(list(files), repo_setup.languages(list(files)))
    assert ("python" in got) == python_project


def settings(repo):
    return json.loads(committed(repo, ".claude/settings.json"))["permissions"]["allow"]


def test_a_helper_script_repo_gets_no_python_rule_but_the_ignore_lines(repos):
    repo = repos / "case"
    make_repo(repo, CARGO | HELPER)
    lines(repos, "apply", repo)
    assert not [rule for rule in settings(repo) if "uv " in rule]
    assert ".venv/" in committed(repo, ".gitignore")  # one script makes a cache too


@pytest.mark.parametrize(
    "own",
    [
        {"permissions": {"allow": []}},  # the owner took the rules out by hand
        {"permissions": {"allow": ["Bash(uv add:*)"]}},  # the old rule
        {"env": {"A": "1"}},  # nothing to add is no reason to change the file
    ],
)
def test_a_helper_script_repo_stays_done_with_its_own_settings(repos, own):
    repo = repos / "case"
    make_repo(repo, CARGO | HELPER)
    lines(repos, "apply", repo)
    git(repo, "merge", "-q", "--ff-only", BRANCH)
    commit_all(repo, {".claude/settings.json": json.dumps(own) + "\n"})
    out = lines(repos, "plan")
    assert line_of(out, "case")[0].startswith("  ✓ case is Claude-forward")


@pytest.mark.parametrize("rules", [["Bash(uv add:*)"], []], ids=["old", "removed"])
def test_a_setup_branch_of_a_helper_script_repo_is_not_stale(repos, rules):
    repo = repos / "case"
    make_repo(repo, CARGO | HELPER)
    lines(repos, "apply", repo)
    git(repo, "switch", "-q", BRANCH)
    text = json.dumps({"permissions": {"allow": rules}}) + "\n"
    (repo / ".claude/settings.json").write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "--amend", "--no-edit")
    git(repo, "switch", "-q", "main")
    out = lines(repos, "plan")
    assert line_of(out, "case")[0].startswith("  ✓ case: ready on " + BRANCH)


def test_native_windows_still_gets_no_allow_rule():
    """No sandbox there: the rule of this repo stays, whatever the project is."""
    assert (repo_setup.ALLOW == {}) == (os.name == "nt")
