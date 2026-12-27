"""scripts/check-private.py reads each commit that a push would publish."""

import subprocess
import sys

import pytest
from hookrun import IDENTITY, ROOT, env_for, git

TERM = "acme-corp"
SCRIPT = ROOT / "scripts" / "check-private.py"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for key, value in IDENTITY.items():
        monkeypatch.setenv(key, value)
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "a.txt", "clean\n", "start")
    git(repo, "branch", "base")
    return repo


@pytest.fixture
def terms(tmp_path):
    path = tmp_path / "terms.txt"
    path.write_text(f"# a comment\n{TERM}\nOldName => NewName\n", encoding="utf-8")
    return path


def commit(repo, name, text, message):
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


def check(repo, terms, *args):
    p = subprocess.run(
        [sys.executable, str(SCRIPT), "--repo", str(repo), "--base", "base", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env_for(PRIVATE_TERMS_FILE=str(terms)),
        check=False,
    )
    assert TERM not in (p.stdout + p.stderr).lower(), "the report repeats the term"
    return p.returncode, p.stdout, p.stderr


def test_clean_commits_pass(repo, terms):
    commit(repo, "b.txt", "nothing here\n", "add b")
    code, out, err = check(repo, terms)
    assert (code, out) == (0, "")
    assert "1 commit(s)" in err


def test_a_term_that_a_later_commit_removes_is_found(repo, terms):
    commit(repo, "b.txt", f"one\nmet {TERM.upper()} today\n", "add b")
    commit(repo, "b.txt", "one\n", "clean up")
    code, out, _ = check(repo, terms)
    assert code == 1
    assert "b.txt:2: term 1 of the private list" in out


def test_a_line_that_starts_with_plus_signs_is_read(repo, terms):
    commit(repo, "b.txt", f"++ {TERM}\n", "add b")
    assert check(repo, terms)[0] == 1


@pytest.mark.parametrize(
    "name, text, message",
    [
        ("b.txt", "x\n", f"work for {TERM}"),
        (f"{TERM}.txt", "x\n", "add a file"),
        ("b.txt", "uses OldName\n", "add b"),
        ("b.txt", "write to someone" + "@company.org\n", "add b"),
        ("b.txt", "see /Users/" + "someone/x\n", "add b"),
    ],
)
def test_each_place_and_kind_is_read(repo, terms, name, text, message):
    commit(repo, name, text, message)
    assert check(repo, terms)[0] == 1


def test_the_git_identity_is_found(repo, terms):
    git(repo, "config", "user.name", "Jordan Doe")
    commit(repo, "b.txt", "made by jordan\n", "add b")
    code, out, _ = check(repo, terms)
    assert code == 1
    assert "git user.name" in out


def test_a_term_that_only_a_merge_adds_is_found(repo, terms):
    git(repo, "switch", "-q", "-c", "side", "base")
    commit(repo, "side.txt", "x\n", "side")
    git(repo, "switch", "-q", "main")
    commit(repo, "b.txt", "x\n", "add b")
    git(repo, "merge", "-q", "--no-ff", "--no-commit", "side")
    commit(repo, "c.txt", f"{TERM}\n", "merge side")
    assert check(repo, terms)[0] == 1


@pytest.mark.parametrize("role", ["AUTHOR", "COMMITTER"])
@pytest.mark.parametrize(
    "part, value, what",
    [
        ("NAME", f"{TERM} dev", "term 1 of the private list"),
        ("EMAIL", f"dev@{TERM}.test", "term 1 of the private list"),
        ("EMAIL", "dev" + "@company.org", "an email address"),
    ],
)
def test_the_identity_in_a_commit_is_read(
    repo, terms, monkeypatch, role, part, value, what
):
    """A push publishes the author and the committer too."""
    monkeypatch.setenv(f"GIT_{role}_{part}", value)
    commit(repo, "b.txt", "x\n", "add b")
    code, out, _ = check(repo, terms)
    assert code == 1
    assert f"{role.lower()}: {what}" in out


@pytest.mark.parametrize(
    "own", ["me" + "@company.org", "1+me" + "@users.noreply.github.com"]
)
def test_the_identity_that_you_set_for_the_repo_passes(repo, terms, monkeypatch, own):
    git(repo, "config", "user.email", own)
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", own)
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "noreply@github.com")
    commit(repo, "b.txt", "x\n", "add b")
    assert check(repo, terms)[:2] == (0, "")


def test_your_own_email_does_not_pass_with_a_term_of_the_list(repo, terms, monkeypatch):
    git(repo, "config", "user.email", f"dev@{TERM}.test")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", f"dev@{TERM}.test")
    commit(repo, "b.txt", "x\n", "add b")
    assert check(repo, terms)[0] == 1


def test_a_private_file_name_with_an_accent_is_not_printed(repo, tmp_path):
    """git writes such a name with escapes, which would hide the term from the check."""
    path = tmp_path / "t.txt"
    path.write_text("M\u00fcller\nsecret\n", encoding="utf-8")
    commit(repo, "M\u00fcller.txt", "secret\n", "add b")
    code, out, _ = check(repo, path)
    assert code == 1
    assert "a file with a private name:1" in out and "ller" not in out


def test_a_pr_text_is_read(repo, terms, tmp_path):
    body = tmp_path / "pr.md"
    body.write_text(f"## What\nfor {TERM}\n", encoding="utf-8")
    code, out, _ = check(repo, terms, "--text", str(body))
    assert code == 1
    assert "pr.md:2" in out


@pytest.mark.parametrize("content", [None, "", "# only a comment\n"])
def test_no_terms_is_an_error_and_not_a_pass(repo, tmp_path, content):
    path = tmp_path / "none.txt"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    code, _, err = check(repo, path)
    assert code == 2
    assert "did NOT run" in err


def test_an_unknown_base_is_an_error(repo, terms):
    assert check(repo, terms, "--base", "no-such-ref")[0] == 2


def test_a_missing_text_file_is_an_error(repo, terms):
    assert check(repo, terms, "--text", "no-such-file.md")[0] == 2
