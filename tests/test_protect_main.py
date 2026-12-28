"""git/protect-main.sh: the Git hook that keeps main from moving inside Claude Code (D45)."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from hookrun import ROOT
from protect_main_helpers import (
    INSTALL,
    SCRIPT,
    SH,
    git_version,
    link_folder,
    make_home,
    needs_config_hooks,
    unreadable,
)

ZERO = "0" * 40
A, B = "a" * 40, "b" * 40

# Each Git that can run a hook from the config: the one on PATH, and Apple's
GITS = [
    g
    for g in dict.fromkeys(filter(None, (shutil.which("git"), "/usr/bin/git")))
    if Path(g).exists() and git_version(g) >= INSTALL.PROTECT_GIT
] or ["git"]


class World:
    def __init__(self, root, git="git"):
        self.root, self.git = root, git
        self.home = root / "home"
        self.values, self.script = make_home(self.home)

    def run(self, *args, cwd=None, **change):
        full = {**self.values, **change}
        return subprocess.run(
            [self.git, *args],
            cwd=cwd or self.repo,
            env={k: v for k, v in full.items() if v is not None},
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=120,
        )

    def ok(self, *args, **kw):
        p = self.run(*args, **kw)
        assert p.returncode == 0, f"{args}: {p.stdout}{p.stderr}"
        return p.stdout.strip()

    def user(self, *args, **kw):
        """The same call from the user's own terminal."""
        return self.ok(*args, CLAUDECODE=None, **kw)

    def refused(self, *args, ref="main", **kw):
        before = self.rev(ref)
        p = self.run(*args, **kw)
        assert p.returncode != 0, f"{args} passed: {p.stdout}{p.stderr}"
        assert "protect-main: refused" in p.stderr, p.stderr
        assert self.rev(ref) == before, f"{args} moved {ref}"
        return p.stderr

    def rev(self, ref, cwd=None):
        return self.ok("rev-parse", "--verify", f"refs/heads/{ref}", cwd=cwd)

    def commit(self, name, cwd=None):
        cwd = cwd or self.repo
        (cwd / name).write_text(name, encoding="utf-8")
        self.ok("add", name, cwd=cwd)
        self.ok("commit", "-qm", name, cwd=cwd)

    def make(self, like=None):
        """`repo`, a clone of `up.git`: main is one commit behind branch `ahead`."""
        self.up = self.root / "up.git"
        self.repo = self.root / "repo"
        if like:  # a copy of another world: much faster than 14 calls of git
            shutil.copytree(like.up, self.up)
            shutil.copytree(like.repo, self.repo)
            config = self.repo / ".git" / "config"
            text = config.read_text(encoding="utf-8")
            assert text.count(like.up.as_posix()) == 1
            text = text.replace(like.up.as_posix(), self.up.as_posix())
            config.write_text(text, encoding="utf-8")
            return self
        self.ok("init", "-q", "--bare", self.up.as_posix(), cwd=self.root)
        self.ok("clone", "-q", self.up.as_posix(), "repo", cwd=self.root)
        self.commit("one")  # the first commit of a repo passes
        self.ok("push", "-q", "origin", "main")  # and so does a new remote branch
        self.ok("switch", "-qc", "ahead")
        self.commit("two")
        self.ok("switch", "-q", "main")
        return self


@pytest.fixture(scope="module")
def first_world(tmp_path_factory):
    return World(tmp_path_factory.mktemp("first-world"), GITS[0]).make()


@pytest.fixture
def world(tmp_path, first_world):
    return World(tmp_path, GITS[0]).make(like=first_world)


# ── refused ─────────────────────────────────────────────────────────────────
ON_MAIN = [
    ("merge", "--ff-only", "ahead"),
    ("merge", "--no-ff", "-m", "m", "ahead"),
    ("cherry-pick", "ahead"),
    ("rebase", "ahead"),
    ("reset", "--hard", "ahead"),
    ("pull", "--ff-only", ".", "ahead"),
    ("pull", "--rebase", ".", "ahead"),
    ("commit", "--allow-empty", "-m", "no"),
    ("commit", "--amend", "-m", "no"),
    ("revert", "--no-edit", "HEAD"),
    ("update-ref", "HEAD", "ahead"),
]
FROM_A_BRANCH = [
    ("update-ref", "refs/heads/main", "ahead"),
    ("branch", "-f", "main", "ahead"),
    ("branch", "-D", "main"),
    ("update-ref", "-d", "refs/heads/main"),
    ("checkout", "-B", "main", "ahead"),
    ("switch", "-C", "main", "ahead"),
    ("branch", "-m", "main", "other"),
    ("symbolic-ref", "refs/heads/main", "refs/heads/ahead"),
    ("push", ".", "ahead:main"),
    ("push", ".", ":main"),
    ("fetch", ".", "ahead:main"),
]


@needs_config_hooks
@pytest.mark.parametrize("args", ON_MAIN, ids=" ".join)
def test_a_change_of_the_checked_out_main_is_refused(world, args):
    err = world.refused(*args)
    assert "git switch -c feature/" in err and "claude.allowMain" in err


@needs_config_hooks
@pytest.mark.parametrize("packed", [False, True], ids=["loose", "packed"])
@pytest.mark.parametrize("args", FROM_A_BRANCH, ids=" ".join)
def test_a_change_of_main_from_another_branch_is_refused(world, args, packed):
    world.ok("switch", "-q", "ahead")
    if packed:
        world.ok("pack-refs", "--all")
    world.refused(*args)


@needs_config_hooks
def test_a_delete_with_the_right_old_value_is_refused(world):
    world.ok("switch", "-q", "ahead")
    for _ in ("loose", "packed"):
        world.refused("update-ref", "-d", "refs/heads/main", world.rev("main"))
        world.ok("pack-refs", "--all")


@needs_config_hooks
@pytest.mark.parametrize("git", GITS)
def test_each_git_refuses_a_commit_and_a_fast_forward(tmp_path, git):
    w = World(tmp_path, git).make()
    w.refused("commit", "--allow-empty", "-m", "no")
    w.refused("merge", "--ff-only", "ahead")


@needs_config_hooks
def test_a_clone_a_worktree_a_submodule_and_a_bare_repo(world):
    copy, wt = world.root / "copy", world.root / "wt"
    world.ok("clone", "-q", world.up.as_posix(), "copy", cwd=world.root)
    world.ok("switch", "-q", "ahead")  # main is free for the other worktree
    world.ok("worktree", "add", "-q", wt.as_posix(), "main")
    file_ok = ("-c", "protocol.file.allow=always")
    world.ok(*file_ok, "submodule", "add", "-q", world.up.as_posix(), "sub")
    commit = ("commit", "--allow-empty", "-m", "no")
    for cwd, args in (
        (copy, commit),
        (wt, commit),
        (world.repo / "sub", commit),
        (world.up, ("update-ref", "-d", "refs/heads/main")),
    ):
        p = world.run(*args, cwd=cwd)
        assert p.returncode != 0 and "protect-main: refused" in p.stderr, cwd


@needs_config_hooks
def test_master_is_protected_like_main(world):
    world.ok("branch", "master")  # a new branch passes
    world.refused("update-ref", "refs/heads/master", "ahead", ref="master")


@needs_config_hooks
def test_another_letter_case_of_the_name_is_refused(world):
    # On the default macOS and Windows volumes refs/heads/MAIN is the file of refs/heads/main
    world.ok("switch", "-q", "ahead")
    world.refused("update-ref", "refs/heads/MAIN", "ahead")


@needs_config_hooks
def test_a_replace_ref_cannot_make_a_commit_part_of_origin(world):
    world.ok("switch", "-q", "ahead")
    main = world.rev("main")
    world.ok("replace", "--graft", main, world.rev("ahead"))
    world.refused("update-ref", "refs/heads/main", "ahead")


@needs_config_hooks
def test_a_rename_onto_main_names_the_commit_of_the_lost_branch(world):
    # Git (files backend) deletes the source branch before it asks about main
    world.ok("switch", "-q", "ahead")
    world.ok("switch", "-qc", "source")
    world.commit("three")
    source = world.rev("source")
    err = world.refused("branch", "-M", "source", "main")
    assert f"git branch <name> {source}" in err


@needs_config_hooks
def test_the_reflog_of_main_can_be_put_back_after_a_refused_rename(world):
    # Git moves the reflog away before it asks, and the next rename overwrites that file
    world.ok("switch", "-q", "ahead")
    before = world.ok("reflog", "show", "main")
    err = world.refused("branch", "-m", "main", "old")
    fix = next(line for line in err.splitlines() if line.startswith("mv "))
    subprocess.run([SH, "-c", fix], check=True, cwd=world.root)
    assert world.ok("reflog", "show", "main") == before != ""
    assert "git branch <name>" not in err  # no branch is lost


@needs_config_hooks
def test_the_message_names_the_changed_files_and_no_command_that_loses_work(world):
    err = world.refused("merge", "--ff-only", "ahead")
    assert "look at git status first" in err
    assert "reset" not in err.split("\nfatal")[0].replace("pull or reset", "")
    assert world.ok("status", "--porcelain") == "A  two"


@needs_config_hooks
def test_a_refused_rebase_can_be_aborted(world):
    world.refused("rebase", "ahead")
    world.ok("rebase", "--abort")
    assert world.ok("status", "--porcelain") == ""
    assert world.ok("symbolic-ref", "HEAD") == "refs/heads/main"


# ── allowed ─────────────────────────────────────────────────────────────────
@needs_config_hooks
def test_work_on_a_feature_branch_passes(world):
    world.ok("switch", "-qc", "feature/a")
    world.commit("f")
    world.ok("commit", "--amend", "-qm", "f2")
    world.ok("rebase", "-q", "ahead")
    (world.repo / "f").write_text("changed", encoding="utf-8")
    world.ok("stash", "-q")
    world.ok("stash", "pop", "-q")
    world.ok("checkout", "-q", "f")
    wt = world.root / "wt"
    world.ok("worktree", "add", "-q", wt.as_posix(), "-b", "feature/b")
    world.commit("w", cwd=wt)
    world.ok("tag", "v1")
    world.ok("pack-refs", "--all")
    world.ok("gc", "-q")
    world.ok("push", "-q", "origin", "feature/a")
    world.ok("fetch", "-q")
    world.ok("branch", "-q", "-D", "ahead")


@needs_config_hooks
def test_a_detached_commit_passes(world):
    world.ok("switch", "-q", "--detach")
    world.commit("d")


@needs_config_hooks
def test_housekeeping_of_main_passes(world):
    for args in (("pack-refs", "--all"), ("gc", "-q"), ("reset", "-q", "--hard")):
        world.ok(*args)
    world.ok("update-ref", "refs/heads/main", world.rev("main"))
    world.ok("gc", "-q", "--prune=now")
    (world.repo / "one").write_text("changed", encoding="utf-8")
    world.ok("stash", "-q")
    world.ok("stash", "pop", "-q")


@needs_config_hooks
def test_the_reftable_format_passes_and_refuses_too(tmp_path):
    w = World(tmp_path, GITS[0])
    w.values["GIT_DEFAULT_REF_FORMAT"] = "reftable"
    w.make()
    w.ok("pack-refs", "--all")
    w.refused("commit", "--allow-empty", "-m", "no")
    w.ok("switch", "-q", "ahead")
    w.refused("branch", "-D", "main")


def merged_pr(world):
    """origin/main gets `ahead`, as after a merged PR; the local main stays behind."""
    world.user("push", "-q", "origin", "ahead:main")
    world.user("update-ref", "refs/remotes/origin/main", "refs/heads/main")


@needs_config_hooks
def test_a_pull_of_a_merged_pr_passes(world):
    merged_pr(world)
    world.ok("pull", "-q", "--ff-only")
    assert world.rev("main") == world.rev("ahead")


@needs_config_hooks
def test_a_plain_pull_of_a_merged_pr_passes(world):
    merged_pr(world)  # the shared config sets pull.rebase
    world.ok("pull", "-q")
    assert world.rev("main") == world.rev("ahead")


@needs_config_hooks
def test_a_fetch_into_main_passes_with_origin_in_the_same_batch(world):
    merged_pr(world)
    world.ok("switch", "-q", "ahead")
    world.ok("fetch", "-q", "origin", "main:main")
    assert world.rev("main") == world.rev("ahead")


@needs_config_hooks
def test_a_reset_to_what_origin_holds_passes(world):
    merged_pr(world)
    world.ok("fetch", "-q")
    world.ok("reset", "-q", "--hard", "origin/main")


@needs_config_hooks
def test_allow_main_passes(world):
    world.ok("config", "claude.allowMain", "true")
    world.commit("m")
    # A push to a repo on this disk moves its main, so that repo must allow it too
    p = world.run("push", "-q", "origin", "main")
    assert p.returncode != 0 and "protect-main: refused" in p.stderr
    world.ok("config", "claude.allowMain", "true", cwd=world.up)
    world.ok("push", "-q", "origin", "main")


@needs_config_hooks
@pytest.mark.parametrize("value", [None, ""], ids=["unset", "empty"])
def test_the_users_terminal_is_not_checked(world, value):
    world.ok("commit", "--allow-empty", "-qm", "mine", CLAUDECODE=value)
    world.ok("push", "-q", "origin", "main", CLAUDECODE=value)


@needs_config_hooks
def test_a_repo_in_a_temp_folder_passes(world):
    world.ok("commit", "--allow-empty", "-qm", "t", PROTECT_MAIN_IN_TEMP=None)
    world.ok("push", "-q", "origin", "main", PROTECT_MAIN_IN_TEMP=None)


# ── fail open ───────────────────────────────────────────────────────────────
def goes_on(world):
    p = world.run("commit", "--allow-empty", "-m", "passes")
    assert p.returncode == 0, p.stderr
    push = world.run("push", "-q", "origin", "main")
    assert push.returncode == 0, push.stderr
    return p.stderr


@needs_config_hooks
@pytest.mark.parametrize(
    "broken",
    ["missing", "if then (", "exit 1\n", "no-such-command\n"],
    ids=["missing", "syntax error", "exit 1", "exit 127"],
)
def test_a_broken_script_never_stops_git(world, broken):
    if broken == "missing":
        world.script.unlink()
    else:
        world.script.write_text(broken, encoding="utf-8")
    assert "main is not protected" in goes_on(world)


@needs_config_hooks
def test_an_unreadable_script_never_stops_git(world):
    with unreadable(world.script):
        assert "main is not protected" in goes_on(world)


@needs_config_hooks
def test_a_missing_script_says_nothing_in_the_users_terminal(world):
    world.script.unlink()
    p = world.run("commit", "--allow-empty", "-m", "mine", CLAUDECODE=None)
    assert p.returncode == 0 and "protect-main" not in p.stderr


# ── the script alone, as Git calls it ───────────────────────────────────────
def hook(world, *args, lines="", before="", **change):
    full = {**world.values, **change}
    command = [SH, SCRIPT.as_posix(), *args]
    if before:  # sourced, so that `before` also holds under a launcher that sets PATH
        command = [SH, "-c", f'{before}; . "$0"', SCRIPT.as_posix(), *args]
    return subprocess.run(
        command,
        cwd=world.repo,
        env={k: v for k, v in full.items() if v is not None},
        input=lines.encode(),
        capture_output=True,
        check=False,
        timeout=60,
    )


@pytest.mark.parametrize(
    ("line", "code"),
    [
        (f"refs/heads/x {A} refs/heads/main {B}", 3),
        (f"HEAD {A} refs/heads/master {B}", 3),
        (f"(delete) {ZERO} refs/heads/main {B}", 3),
        (f"main@{{1 day ago}} {A} refs/heads/main {B}", 3),
        (f"refs/heads/main {A} refs/heads/main {ZERO}", 0),
        (f"refs/heads/main {A} refs/heads/main {A}", 0),
        (f"refs/heads/main {A} refs/heads/topic {B}", 0),
        (f"refs/tags/main {A} refs/tags/main {B}", 0),
    ],
)
def test_push_lines(world, line, code):
    url = "https://example.invalid/r"
    p = hook(world, "pre-push", "origin", url, lines=line + "\n")
    assert p.returncode == code, p.stderr


@pytest.fixture
def outside_link(tmp_path):
    """A link in a temp folder that leads out of it."""
    assert not ROOT.as_posix().startswith(("/tmp/", "/private/tmp/")), (
        "run these tests from a checkout that is not in a temp folder"
    )
    link = tmp_path / "out"
    link_folder(link, ROOT)
    return link


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("{up}", 0),
        ("file://{up}", 0),
        ("file:///{bare}", 0),
        ("../up.git", 0),
        ("https://example.invalid/{bare}", 3),
        ("ssh://example.invalid/{bare}", 3),
        ("git@example.invalid:r.git", 3),
        ("/no/such/folder", 3),
        ("{link}", 3),
    ],
)
def test_only_a_remote_in_a_temp_folder_is_exempt(world, outside_link, url, code):
    up = world.up.as_posix()
    url = url.format(up=up, bare=up.lstrip("/"), link=outside_link.as_posix())
    line = f"refs/heads/main {A} refs/heads/main {B}\n"
    p = hook(world, "pre-push", "origin", url, lines=line, PROTECT_MAIN_IN_TEMP=None)
    assert p.returncode == code, p.stderr


@pytest.mark.parametrize(
    ("windows_form", "unix_form", "temp"),
    [
        ("", "/tmp/r", True),
        ("", "/private/var/folders/x/T/r", True),
        ("", "/c/Users/me/AppData/Local/Temp/r", True),
        ("C:/Users/me/AppData/Local/Temp/r", "/tmp/r", True),
        ("c:/users/RUNNER~1/AppData/Local/Temp", "/tmp", True),
        ("D:/Users/a b/AppData/Local/Temp/r", "/d/x", True),
        # /tmp of Git Bash follows TMP, which a session can set to any folder
        ("C:/Users/me/git/r", "/tmp/r", False),
        ("C:/Users/me/git/AppData/Local/Temp/r", "/c/x", False),
        ("C:/Users/me/AppData/Local/Temporary/r", "/c/x", False),
        ("", "/c/Users/me/git/AppData/Local/Temp/r", False),
        ("", "/home/me/tmp/r", False),
    ],
)
def test_the_temp_folders_of_each_system(windows_form, unix_form, temp, tmp_path):
    """in_temp of the script, with `cd` and `pwd` as each sh answers them."""
    text = SCRIPT.read_text(encoding="utf-8")
    function = re.search(
        r"^in_temp\(\) \{\n.*?^\}\n", text, re.MULTILINE | re.DOTALL
    ).group(0)
    stubs = (
        "cd() { :; }\n"
        'pwd() { if [ "$1" = -W ]; then [ -n "$W" ] && echo "$W"; else echo "$U"; fi; }\n'
    )
    # A file, not -c: Git for Windows reads quotes in an argument its own way
    probe = tmp_path / "probe.sh"
    probe.write_bytes(f"{stubs}{function}W=$1 U=$2\nin_temp x\n".encode())
    p = subprocess.run(
        [SH, probe.as_posix(), windows_form, unix_form],
        capture_output=True,
        check=False,
    )
    assert p.returncode == (0 if temp else 1), p.stderr


@needs_config_hooks
def test_a_push_to_main_is_refused_and_a_new_branch_passes(world):
    world.ok("push", "-q", "origin", "ahead:topic")
    for spec in ("ahead:main", ":main"):
        p = world.run("push", "origin", spec)
        assert p.returncode != 0 and "protect-main: refused: push" in p.stderr
    assert world.ok("rev-parse", "main", cwd=world.up) == world.rev("main")


@needs_config_hooks
def test_the_repos_own_pre_push_hook_still_gets_its_lines(world):
    own = world.repo / ".git" / "hooks" / "pre-push"
    own.parent.mkdir(exist_ok=True)
    own.write_bytes(b"#!/bin/sh\ncat >../seen\n")
    own.chmod(0o755)
    world.ok("push", "-q", "origin", "ahead:topic")
    assert "refs/heads/topic" in (world.root / "seen").read_text(encoding="utf-8")


@needs_config_hooks
def test_a_forced_push_cannot_rewind_a_remote_main(world):
    world.user("push", "-q", "origin", "ahead:main")
    world.user("fetch", "-q")
    before = world.ok("rev-parse", "main", cwd=world.up)
    # origin/main holds HEAD~1 of it, which allows a local move and never a push
    p = world.run("push", "-f", "origin", "ahead~1:main")
    assert p.returncode != 0 and "protect-main: refused: push" in p.stderr
    assert world.ok("rev-parse", "main", cwd=world.up) == before


@needs_config_hooks
def test_a_local_rewind_to_what_origin_holds_passes(world):
    merged_pr(world)
    world.ok("pull", "-q", "--ff-only")
    world.ok("reset", "-q", "--hard", "HEAD~1")
    world.ok("switch", "-q", "ahead")
    world.ok("branch", "-f", "main", "origin/main")
    world.ok("update-ref", "refs/heads/main", "origin/main~1")


# ── cost and input ──────────────────────────────────────────────────────────
def test_lines_without_main_start_no_program(world):
    lines = "".join(f"{ZERO} {A} refs/tags/t{i}\n" for i in range(1000))
    lines += f"{A} {B} refs/heads/mainline\n{ZERO} {A} HEAD\n"
    args = ("reference-transaction", "prepared")
    p = hook(world, *args, lines=lines, before="PATH=/nowhere")
    assert (p.returncode, p.stderr) == (0, b"")


def test_only_the_prepared_state_refuses(world):
    lines = f"{ZERO} {A} refs/heads/main\n"
    for state in ("preparing", "committed", "aborted"):
        assert hook(world, "reference-transaction", state, lines=lines).returncode == 0
    assert hook(world, "reference-transaction", "prepared", lines=lines).returncode == 3


def test_the_shared_config_does_not_switch_the_hook_on():
    # Each user includes that tracked file already: a `git pull` must not add a hook
    text = (ROOT / "git" / "config.shared").read_text(encoding="utf-8")
    assert "protect-main" not in text and "[hook" not in text


def test_the_script_is_checked_out_with_unix_line_ends():
    out = subprocess.run(
        ["git", "-C", str(ROOT), "check-attr", "eol", "--", "git/protect-main.sh"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    assert out.strip().endswith("eol: lf")
    assert b"\r" not in SCRIPT.read_bytes()
