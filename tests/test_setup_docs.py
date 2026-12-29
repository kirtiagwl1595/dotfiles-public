"""`repo_setup.py docs`: every .md file of the project standard, checked in an existing repo (D40)."""

import os
import re
import subprocess
import sys

import pytest
from hookrun import IDENTITY, ROOT, can_symlink, env_for

CLAUDE = ROOT / "claude"
# The stand-in for `gh` is a shell script
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="needs a sh script")
TEMPLATES = CLAUDE / "templates"
BACKLOG = "docs/backlog.md"
RULES = {"CLAUDE.md", "AGENTS.md", BACKLOG}
PRIVATE = {"docs/threat-model.md", "tests/fixtures/README.md"}
STUBS = {"AGENTS.md", "ARCHITECTURE.md", "README.md", "docs/design.md"}


def git(repo, *args):
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


@pytest.fixture
def repo(tmp_path, monkeypatch):
    # A throwaway home: the list of repos that are not yours is read from it
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("FORGE_GIT_USER", "me")
    for name, value in IDENTITY.items():
        monkeypatch.setenv(name, value)
    root = tmp_path / "git/case"
    root.mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    (root / "app.txt").write_text("x\n", encoding="utf-8")
    return root


def commit(repo, files=None):
    for name, text in (files or {}).items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "work")


def script(name, *args):
    return subprocess.run(
        [sys.executable, "-B", str(CLAUDE / name), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        env=env_for(PYTHONUTF8="1"),
    )


def link(path, target):
    if not can_symlink(path.parent):
        pytest.skip("this user may not make symlinks")
    path.symlink_to(target)


def status_of(repo):
    return subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout


def no_login(tmp_path, monkeypatch):
    """A `gh` that knows no login, as in the sandbox."""
    monkeypatch.delenv("FORGE_GIT_USER")
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "gh").write_bytes(b"#!/bin/sh\nexit 1\n")
    (tools / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")


def scaffold(repo, *args, kind="other"):
    result = script("scaffold.py", kind, repo, *args)
    assert result.returncode == 0, result.stderr
    return result


def docs(repo):
    """{file: what to fix, '' when it is in order} as the command prints it."""
    result = script("repo_setup.py", "docs", repo)
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()[1:]  # the first line names the branch
    found = {}
    for line in lines:
        mark, name, why = re.fullmatch(r"  ([✓!]) ([^:]+)(?:: (.+))?", line).groups()
        assert (mark == "!") == bool(why), line
        found[name] = why or ""
    return found


def note(repo):
    """The note of `plan` over the folder of repos."""
    result = script("repo_setup.py", "plan", repo.parent)
    assert result.returncode == 0, result.stderr
    (line,) = [x for x in result.stdout.splitlines() if " case" in x]
    return line.partition("/setup-repo: ")[2].rstrip(")")


def fill(repo):
    """Replace each placeholder, as a user or /setup-repo does."""
    for name in STUBS:
        text = (repo / name).read_text(encoding="utf-8")
        (repo / name).write_text(
            text.replace("Planned (M1)", "Real text"), encoding="utf-8"
        )


def test_every_template_doc_is_checked(repo):
    """A new .md file in the templates needs no change in the code."""
    scaffold(repo, "--private")
    commit(repo)
    folders = [p for p in TEMPLATES.iterdir() if p.is_dir()]
    want = {
        p.relative_to(folder).as_posix()
        for folder in folders
        for p in folder.rglob("*.md")
    }
    assert set(docs(repo)) == want


def test_a_repo_with_no_docs_lacks_the_standard(repo):
    commit(repo)
    found = docs(repo)
    assert set(found.values()) == {"missing"}
    assert set(found) >= RULES | {"README.md", "ARCHITECTURE.md", "docs/decisions.md"}
    assert not PRIVATE & set(found)


@pytest.mark.parametrize("kind", ["python", "rust", "other"])
@pytest.mark.parametrize("private", [False, True], ids=["normal", "private"])
def test_a_new_project_that_is_filled_in_is_in_order(repo, kind, private):
    scaffold(repo, *(["--private"] if private else []), kind=kind)
    commit(repo)
    stubs = STUBS if kind == "other" else STUBS - {"AGENTS.md"}
    assert {k for k, why in docs(repo).items() if why == "not filled in"} == stubs
    fill(repo)
    commit(repo)
    assert not any(docs(repo).values()), docs(repo)
    assert note(repo) == ""


def test_a_real_planned_line_is_not_a_placeholder(repo):
    scaffold(repo)
    fill(repo)
    with (repo / "ARCHITECTURE.md").open("a", encoding="utf-8") as f:
        f.write("Planned (M1): the export to CSV.\n")
    commit(repo)
    assert docs(repo)["ARCHITECTURE.md"] == ""


@pytest.mark.parametrize(
    "old", ["TODO.md", "todo", "docs/TODO.md", "TASKS.txt", "docs/tasks.md"]
)
def test_a_backlog_under_another_name_is_named(repo, old):
    commit(repo, {old: "- one\n"})
    assert docs(repo)[BACKLOG] == f"named {old}"
    assert f"{BACKLOG} is named {old}" in note(repo)


@pytest.mark.parametrize("other", ["src/tasks.py", "docs/old/todo.md", "todo/a.md"])
def test_code_and_deeper_files_are_not_a_backlog(repo, other):
    commit(repo, {other: "x\n"})
    assert docs(repo)[BACKLOG] == "missing"


def test_a_doc_in_another_folder_is_named(repo):
    commit(repo, {"DECISIONS.md": "x\n", "docs/architecture.md": "x\n"})
    found = docs(repo)
    assert found["docs/decisions.md"] == "named DECISIONS.md"
    assert found["ARCHITECTURE.md"] == "named docs/architecture.md"


def test_names_that_every_tool_knows_are_in_order(repo):
    """GitHub reads README.rst and an upper-case PR template: a rename helps nobody."""
    upper = ".github/PULL_REQUEST_TEMPLATE.md"
    commit(repo, {"README.rst": "x\n", upper: "x\n"})
    found = docs(repo)
    assert found["README.md"] == ""
    assert found[".github/pull_request_template.md"] == ""
    # A README of another folder is not the README of the repo
    commit(repo, {"docs/README.md": "x\n"})
    git(repo, "rm", "-q", "README.rst")
    commit(repo)
    assert docs(repo)["README.md"] == "missing"


def test_a_doc_must_be_listed_and_named(repo):
    scaffold(repo)
    fill(repo)
    for name in ("docs/README.md", "AGENTS.md"):
        lines = (repo / name).read_text(encoding="utf-8").splitlines(keepends=True)
        kept = "".join(x for x in lines if "backlog.md" not in x)
        (repo / name).write_text(kept, encoding="utf-8")
    commit(repo)
    found = docs(repo)
    assert found.pop(BACKLOG) == "not listed in docs/README.md; not named in AGENTS.md"
    # README.md and the PR template are in neither file of the template: no fault
    assert not any(found.values()), found


def test_an_old_doc_that_is_not_utf8_does_not_stop_the_run(repo):
    commit(repo, GOOD)
    (repo / "ARCHITECTURE.md").write_bytes(b"caf\xe9\n")
    commit(repo)
    assert docs(repo)["ARCHITECTURE.md"] == "not named in AGENTS.md"
    assert note(repo) == ""


def test_a_branch_left_by_a_squash_merge_is_not_read(repo):
    commit(repo)
    assert script("repo_setup.py", "apply", repo).returncode == 0
    git(repo, "merge", "-q", "--squash", "chore/claude-forward")
    commit(repo, GOOD)
    assert docs(repo)[BACKLOG] == "" == note(repo)
    # Docs on a branch from the current default branch wait there: read them
    git(repo, "switch", "-q", "-C", "chore/claude-forward")
    commit(repo, {"ARCHITECTURE.md": "x\n"})
    git(repo, "switch", "-q", "main")
    assert docs(repo)["ARCHITECTURE.md"] != "missing"


def test_docs_that_wait_in_an_open_pr_are_seen_after_a_commit_on_main(repo):
    commit(repo, {k: v for k, v in GOOD.items() if k != BACKLOG})
    assert script("repo_setup.py", "apply", repo).returncode == 0
    git(repo, "merge", "-q", "--ff-only", "chore/claude-forward")
    git(repo, "switch", "-q", "chore/claude-forward")
    commit(repo, {BACKLOG: "# Backlog\n"})
    git(repo, "switch", "-q", "main")
    commit(repo, {"app.txt": "new\n"})
    assert docs(repo)[BACKLOG] == "" == note(repo)


def test_a_linked_rules_file_is_read_through_the_link(repo):
    commit(repo, {"CLAUDE.md": GOOD["AGENTS.md"], BACKLOG: "# Backlog\n"})
    link(repo / "AGENTS.md", "CLAUDE.md")
    commit(repo)
    assert docs(repo)[BACKLOG] == "" == note(repo)
    (repo / "AGENTS.md").unlink()
    (repo / "AGENTS.md").symlink_to("gone.md")
    commit(repo)
    assert docs(repo)[BACKLOG] == "not named in AGENTS.md"


@pytest.mark.parametrize("name", [".claude/settings.json", ".gitignore"])
def test_a_broken_file_that_is_no_doc_does_not_stop_the_check(repo, name):
    (repo / name).parent.mkdir(exist_ok=True)
    (repo / name).write_bytes(b"{caf\xe9")
    commit(repo)
    assert docs(repo)[BACKLOG] == "missing"


def test_a_missing_index_is_reported_once(repo):
    commit(repo, {BACKLOG: "# Backlog\n"})
    found = docs(repo)
    assert found[BACKLOG] == ""
    assert found["docs/README.md"] == found["AGENTS.md"] == "missing"


@pytest.mark.parametrize(
    "files, group",
    [
        ({"docs/threat-model.md": "x\n"}, PRIVATE),
        ({".pre-commit-config.yaml": "- id: no-data-files\n"}, PRIVATE),
    ],
    ids=["threat-model", "data-check"],
)
def test_optional_docs_count_only_where_they_are_used(repo, files, group):
    commit(repo, files)
    assert set(docs(repo)) & PRIVATE == group


def test_the_setup_branch_is_read_first(repo):
    commit(repo)
    git(repo, "switch", "-qc", "chore/claude-forward")
    commit(repo, {BACKLOG: "# Backlog\n"})
    git(repo, "switch", "-q", "main")
    result = script("repo_setup.py", "docs", repo)
    assert "chore/claude-forward" in result.stdout.splitlines()[0]
    assert docs(repo)[BACKLOG] == ""


def test_the_command_works_from_a_subfolder_and_changes_nothing(repo):
    commit(repo, {"src/a.txt": "x\n", "TODO.md": "x\n"})
    assert docs(repo / "src") == docs(repo)
    assert status_of(repo) == "" and (repo / "TODO.md").is_file()


@pytest.mark.parametrize("make", [False, True], ids=["no-repo", "no-commit"])
def test_nothing_to_read_is_a_message_and_exit_2(repo, tmp_path, make):
    target = repo if make else tmp_path / "nothing"
    result = script("repo_setup.py", "docs", target)
    assert result.returncode == 2
    assert result.stderr and "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "tracked, local, want",
    [
        ({}, None, "missing"),
        ({}, "# mine\n", ""),
        ({"AGENTS.md": "x\n"}, "# mine\n", "no `@AGENTS.md` line"),
        ({"AGENTS.md": "x\n"}, "@AGENTS.md\n\n# mine\n", ""),
        ({"AGENTS.md": "x\n", "CLAUDE.md": "x\n"}, "# mine\n", ""),
    ],
    ids=["none", "no-rules", "rules-lost", "imported", "team-claude-md"],
)
def test_a_team_repo_is_checked_only_for_your_own_file(repo, tracked, local, want):
    commit(repo, tracked | {"TODO.md": "team\n"})
    git(repo, "remote", "add", "origin", "https://github.com/acme/case.git")
    if local:
        (repo / "CLAUDE.local.md").write_text(local, encoding="utf-8")
    assert docs(repo) == {"CLAUDE.local.md": want}


@POSIX
@pytest.mark.parametrize("command", ["docs", "team"])
def test_an_unknown_login_is_not_called_a_team_repo(
    repo, tmp_path, monkeypatch, command
):
    """In the sandbox the login cannot be read: the user's own repo then looked like a team repo."""
    no_login(tmp_path, monkeypatch)
    commit(repo)
    git(repo, "remote", "add", "origin", "https://github.com/me/case.git")
    result = script("repo_setup.py", command, repo)
    assert (result.returncode, result.stdout) == (2, "")
    assert "login" in result.stderr and "sandbox" in result.stderr
    # A server with no login at all: the user can name the account
    assert "FORGE_GIT_USER" in result.stderr
    monkeypatch.setenv("FORGE_GIT_USER", "other")
    assert script("repo_setup.py", "team", repo).stdout == "me\n"


def test_an_origin_on_this_disk_has_no_login_to_miss(repo, tmp_path, monkeypatch):
    monkeypatch.delenv("FORGE_GIT_USER")
    commit(repo)
    git(repo, "remote", "add", "origin", str(tmp_path / "bare.git"))
    result = script("repo_setup.py", "team", repo)
    assert result.returncode == 0, result.stderr


@POSIX
def test_the_check_runs_no_program_that_the_git_config_names(repo, tmp_path):
    """A partial clone fetches a missing file with a command from .git/config."""
    commit(repo, GOOD)
    git(repo, "config", "uploadpack.allowFilter", "true")
    clone = tmp_path / "clones/case"
    clone.parent.mkdir()
    url = f"file://{repo}"
    git(tmp_path, "clone", "-q", "-o", "disk", "--filter=blob:none", url, str(clone))
    # An origin on this disk is a team repo, so the partial clone comes from another remote
    git(clone, "remote", "add", "origin", "https://github.com/me/case.git")
    commit(repo, {"AGENTS.md": GOOD["AGENTS.md"] + "- new\n"})
    git(clone, "fetch", "-q", "disk")  # brings the commit, not the new text
    git(clone, "update-ref", "refs/remotes/origin/main", "refs/remotes/disk/main")
    ran = tmp_path / "ran"
    fetch = tmp_path / "fetch.sh"
    fetch.write_text(f"#!/bin/sh\ntouch '{ran}'\nexit 1\n", encoding="utf-8")
    fetch.chmod(0o755)
    git(clone, "config", "remote.disk.uploadpack", str(fetch))
    result = script("repo_setup.py", "docs", clone)
    assert not ran.exists()
    # A file that is not here is not a doc with a fault
    assert result.returncode == 2 and "AGENTS.md" in result.stderr
    assert "Traceback" not in result.stderr and "!" not in result.stdout
    # The run over all repos still gives the other results of this repo
    git(clone, "config", "--unset", "remote.disk.uploadpack")
    plan = script("repo_setup.py", "plan", clone.parent)
    assert "docs not checked" in plan.stdout and "→ case" in plan.stdout


@POSIX
@pytest.mark.parametrize("url", ["https://github.com", "https://github.com/"])
def test_an_origin_with_no_owner_is_never_your_own(repo, tmp_path, monkeypatch, url):
    """No owner and no login are both empty: that is not a match."""
    no_login(tmp_path, monkeypatch)
    commit(repo)
    git(repo, "remote", "add", "origin", url)
    assert script("repo_setup.py", "team", repo).returncode == 2
    plan = script("repo_setup.py", "plan", repo.parent)
    assert "case: team repo" in plan.stdout


# ── the note of a bulk run ──────────────────────────────────────────────────
GOOD = {
    "CLAUDE.md": "@AGENTS.md\n",
    "AGENTS.md": "# r\n- `docs/backlog.md`: planned work\n",
    BACKLOG: "# Backlog\n",
}


def test_a_no_to_the_standard_docs_does_not_come_back(repo):
    """Three files are enough: the other docs are an offer, not a rule."""
    commit(repo, GOOD)
    assert docs(repo)["ARCHITECTURE.md"] == "missing"  # /setup-repo still shows it
    assert note(repo) == ""


@pytest.mark.parametrize("own", ["ARCHITECTURE.md", "docs/README.md"])
def test_one_doc_of_your_own_is_not_a_yes_to_the_standard(repo, own):
    named = GOOD["AGENTS.md"] + f"- `{own}`\n"
    commit(repo, GOOD | {own: "backlog.md\n", "AGENTS.md": named})
    assert note(repo) == ""


def test_plan_names_each_file_to_fix(repo):
    commit(repo)
    assert note(repo) == "no CLAUDE.md, no AGENTS.md, no docs/backlog.md"
    commit(repo, GOOD | {"ARCHITECTURE.md": "x\n", "docs/README.md": "x\n"})
    line = note(repo)
    assert "no docs/design.md" in line
    assert "docs/backlog.md is not listed in docs/README.md" in line


# ── scaffold.py --only ──────────────────────────────────────────────────────
def files(root):
    return {
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }


def test_only_adds_one_file(repo):
    result = scaffold(repo, "--existing", "--only", BACKLOG)
    assert files(repo) == {"app.txt", BACKLOG}
    assert f"+ {BACKLOG}" in result.stdout
    assert not result.stderr and "next:" not in result.stdout


@pytest.mark.parametrize("name", ["nope.md", "AGENTS.md"])
def test_only_refuses_a_file_that_it_cannot_add(repo, name):
    """With --existing, AGENTS.md needs the real commands of the repo."""
    result = script("scaffold.py", "other", repo, "--existing", "--only", name)
    assert result.returncode == 2 and name in result.stderr
    assert files(repo) == {"app.txt"}


@pytest.mark.parametrize("args", [(), ("--only", BACKLOG), ("--check",)])
def test_no_second_backlog(repo, args):
    (repo / "TODO.md").write_text("- one\n", encoding="utf-8")
    result = scaffold(repo, "--existing", *args)
    assert BACKLOG not in files(repo) and f"+ {BACKLOG}" not in result.stdout
    # The full run makes docs/ for its other files first
    make = "mkdir -p docs && " if args else ""
    assert f": {make}git mv TODO.md docs/backlog.md" in result.stderr
    if args != ("--check",):
        return
    (repo / "docs").mkdir()
    again = scaffold(repo, "--existing", *args)
    assert ": git mv TODO.md docs/backlog.md" in again.stderr
    assert (repo / "TODO.md").read_text(encoding="utf-8") == "- one\n"


def test_only_a_doc_can_have_another_name(repo):
    """`docs/settings.md` is not the `.gemini/settings.json` of the standard."""
    (repo / "docs").mkdir()
    (repo / "docs/settings.md").write_text("x\n", encoding="utf-8")
    (repo / "DECISIONS.md").write_text("x\n", encoding="utf-8")
    result = scaffold(repo, "--existing")
    assert ".gemini/settings.json" in files(repo)
    assert "docs/decisions.md" not in files(repo) and "DECISIONS.md" in result.stderr


def test_no_rename_command_through_a_link(repo, tmp_path):
    """`git mv` into a linked docs/ could write outside the repo."""
    (tmp_path / "outside").mkdir()
    link(repo / "docs", tmp_path / "outside")
    (repo / "TODO.md").write_text("x\n", encoding="utf-8")
    result = script("scaffold.py", "other", repo, "--existing", "--only", BACKLOG)
    assert result.returncode == 2 and "symlink" in result.stderr
    assert "git mv" not in result.stderr


# ── the docs and skills that use it ─────────────────────────────────────────
def test_every_rules_template_says_where_planned_work_goes():
    rules = list(TEMPLATES.glob("*/AGENTS.md"))
    assert len(rules) == 3
    assert not [p for p in rules if f"`{BACKLOG}`" not in p.read_text(encoding="utf-8")]


def test_the_skill_shows_all_docs_and_offers_each_fix():
    skill = (CLAUDE / "skills/setup-repo/SKILL.md").read_text(encoding="utf-8")
    assert 'PY docs "$PWD"' in skill
    assert f"--only {BACKLOG}" in skill and "git mv" in skill
    # The script refuses a linked docs/, so its command is the one to run
    rename = next(x for x in skill.splitlines() if "`named TODO.md`" in x)
    assert "SCAFFOLD" in rename and "symlink" in rename
    assert "tests/test_docs.py" in skill


# ── --ref, the same meaning as in `layout` ──────────────────────────────────
def test_docs_reads_a_named_ref(repo):
    commit(repo, GOOD)
    git(repo, "switch", "-qc", "feature/x")
    commit(repo, {"ARCHITECTURE.md": "x\n"})
    git(repo, "switch", "-q", "main")
    assert docs(repo)["ARCHITECTURE.md"] == "missing"
    named = script("repo_setup.py", "docs", repo, "--ref=feature/x")
    assert named.returncode == 0, named.stderr
    assert named.stdout.splitlines()[0].endswith(" feature/x")
    assert "  ! ARCHITECTURE.md: not named in AGENTS.md" in named.stdout


@pytest.mark.parametrize("command", ["docs", "layout"])
@pytest.mark.parametrize(
    "extra", [("--ref=nope",), ("--ref=",), ("--ref=-x",), ("--ref", "main")]
)
def test_a_bad_ref_is_a_message_and_exit_2(repo, command, extra):
    """`--ref main` with a space would read the default branch and say nothing."""
    commit(repo, GOOD)
    result = script("repo_setup.py", command, repo, *extra)
    assert (result.returncode, result.stdout) == (2, ""), result.stderr
    assert "ref" in result.stderr and "Traceback" not in result.stderr
