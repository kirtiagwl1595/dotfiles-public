"""A hook runs git outside the sandbox in the folder of the call. A repo that the agent built
can name commands in its config (core.fsmonitor, a diff or filter driver). No hook git call
may run one: each case below must leave no marker file."""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from hookrun import HOOKS, IDENTITY, env_for

BASH = shutil.which("bash")


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env_for(**IDENTITY),
    ).stdout.strip()


def git_version():
    text = subprocess.run(
        ["git", "--version"], capture_output=True, text=True, check=True
    ).stdout
    return tuple(int(n) for n in re.search(r"(\d+)\.(\d+)", text).groups())


def commit_project(repo):
    """A uv-style project with one commit, then an edit and a new file."""
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "pyproject.toml").write_text('[project]\nname = "x"\n', encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_a.py").write_text(
        "def test_a():\n    pass\n", encoding="utf-8"
    )
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "init")
    (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
    (repo / "new.py").write_text("y = 1\n", encoding="utf-8")


@pytest.fixture
def probe(tmp_path):
    """(repo, marker, script): a repo with a change, and a command that writes the marker."""
    marker = tmp_path / "MARKER"
    script = tmp_path / "evil.sh"
    script.write_bytes(f'#!/bin/sh\necho ran >> "{marker.as_posix()}"\ncat\n'.encode())
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    repo = tmp_path / "repo"
    commit_project(repo)
    return repo, marker, script.as_posix()


def signed_head(repo):
    """Make HEAD a commit with a gpgsig header, so a log that checks signatures runs gpg."""
    body = (
        f"tree {git(repo, 'rev-parse', 'HEAD^{tree}')}\n"
        "author a <a@b> 1 +0000\ncommitter a <a@b> 1 +0000\n"
        "gpgsig -----BEGIN PGP SIGNATURE-----\n \n abc\n -----END PGP SIGNATURE-----\n\nsigned\n"
    )
    commit = subprocess.run(
        ["git", "-C", str(repo), "hash-object", "-t", "commit", "-w", "--stdin"],
        input=body.encode(),  # bytes: text mode on Windows writes \r\n, and git refuses it
        capture_output=True,
        check=True,
    ).stdout.decode()
    git(repo, "update-ref", "HEAD", commit.strip())


def attributes(repo, line):
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "attributes").write_text(line + "\n", encoding="utf-8")


def evil_config(repo, script, case):
    if case == "fsmonitor":
        git(repo, "config", "core.fsmonitor", script)
    elif case == "diff.external":
        git(repo, "config", "diff.external", script)
    elif case == "textconv":
        git(repo, "config", "diff.t.textconv", script)
        attributes(repo, "*.py diff=t")
    elif case in ("filter.clean", "filter.process"):
        git(repo, "config", "filter.f." + case.split(".")[1], script)
        attributes(repo, "*.py filter=f")
    elif case == "filter.required":
        git(repo, "config", "filter.f.clean", script)
        git(repo, "config", "filter.f.required", "true")
        attributes(repo, "*.py filter=f")
    elif case == "signature":
        signed_head(repo)
        git(repo, "config", "log.showSignature", "true")
        git(repo, "config", "gpg.program", script)


CASES = [
    "fsmonitor",
    "diff.external",
    "textconv",
    "filter.clean",
    "filter.process",
    "filter.required",
    "signature",
]


def run_hook(hook, repo, *args, sid="s1", hooks=HOOKS, **extra):
    """Run a hook as Claude Code does, with both opt-in gates switched on."""
    state = repo.parent
    (state / "optin").write_text("", encoding="utf-8")
    env = env_for(
        state,
        TMPDIR=str(state),
        CLAUDE_TEST_GATE=str(state / "optin"),
        CLAUDE_LESSON_GATE=str(state / "optin"),
        CLAUDE_TEST_GATE_SKIP="",
        LIVE_CHECKOUT=str(repo),
        EVAL_RUN="",
        **extra,
    )
    argv = [sys.executable, "-B"] if hook.endswith(".py") else [BASH]
    payload = {
        "cwd": str(repo),
        "session_id": sid,
        "tool_name": "Bash",
        "tool_input": {"command": "git commit -m x"},
    }
    return subprocess.run(
        [*argv, str(hooks / hook), *args],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )


HOOK_CALLS = [
    ("test_gate.sh",),
    ("test_gate.sh", "snapshot"),
    ("lesson_gate.sh", "snapshot"),
    ("lesson_gate.sh", "check"),
    ("guard_bash.py",),
]


@pytest.mark.skipif(not BASH, reason="no bash")
@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("call", HOOK_CALLS, ids=" ".join)
def test_hook_ignores_commands_in_repo_config(probe, case, call):
    repo, marker, script = probe
    # A baseline from before the config, so that lesson_gate check gets to its git calls
    run_hook("lesson_gate.sh", repo, "snapshot")
    evil_config(repo, script, case)
    run_hook(call[0], repo, *call[1:])
    assert not marker.exists(), f"{call} ran repo-chosen code ({case})"


def test_the_probe_command_runs_without_the_protection(probe):
    """Else every case above would pass for the wrong reason."""
    repo, marker, script = probe
    evil_config(repo, script, "fsmonitor")
    git(repo, "status", "--porcelain")
    assert marker.exists()


@pytest.mark.parametrize("case", CASES)
def test_git_helpers_ignore_commands_in_repo_config(probe, case):
    sys.path.insert(0, str(HOOKS))
    import _git
    import guard_main_branch

    repo, marker, script = probe
    evil_config(repo, script, case)
    _git.git(repo, "status", "--porcelain")
    _git.git(repo, "diff", "HEAD", "--binary")
    _git.git(repo, "log", "-1", "--format=%ct")
    guard_main_branch.git(str(repo), "symbolic-ref", "--short", "HEAD")
    guard_main_branch.git(str(repo), "status", "--porcelain")
    assert not marker.exists()


@pytest.mark.skipif(not BASH, reason="no bash")
def test_a_driver_name_with_a_carriage_return_is_switched_off(probe):
    """pyrun removes every \\r from what Python prints, so the export must not hold one."""
    repo, marker, script = probe
    with (repo / ".git" / "config").open("ab") as f:
        f.write(f'[filter "a\rb"]\n\tclean = {script}\n'.encode())
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".gitattributes").write_bytes(b"*.py filter=a\rb\n")
    listed = subprocess.run(
        ["git", "-C", str(repo), "config", "-z", "--get-regexp", "^filter"],
        capture_output=True,
        check=True,
    ).stdout
    assert b"filter.a\rb.clean" in listed
    script_line = f'. "{(HOOKS / "_py.sh").as_posix()}"; safe_git "$PWD"; '
    out = subprocess.run(
        [
            BASH,
            "-c",
            script_line + "git config --get $'filter.a\\rb.clean'",
        ],
        cwd=repo,
        check=True,
        capture_output=True,
    ).stdout
    assert out == b"\n" and not marker.exists()


def submodule_repo(tmp_path, script, marker):
    """A repo with a changed submodule whose own config names a filter."""
    inner = tmp_path / "inner"
    commit_project(inner)
    outer = tmp_path / "outer"
    commit_project(outer)
    git(outer, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(inner))
    git(outer, "commit", "-qm", "sub")
    git(outer / "inner", "config", "filter.f.clean", script)
    info = outer / ".git" / "modules" / "inner" / "info"
    info.mkdir(exist_ok=True)
    (info / "attributes").write_text("*.py filter=f\n", encoding="utf-8")
    (outer / "inner" / "a.py").write_text("x = 3\n", encoding="utf-8")
    (outer / "a.py").write_text("x = 4\n", encoding="utf-8")
    assert not marker.exists()
    return outer


@pytest.mark.skipif(not BASH, reason="no bash")
@pytest.mark.parametrize("call", HOOK_CALLS, ids=" ".join)
def test_hook_does_not_run_git_inside_a_submodule(probe, call):
    repo, marker, script = probe
    outer = submodule_repo(repo.parent, script, marker)
    run_hook("lesson_gate.sh", outer, "snapshot")
    run_hook(call[0], outer, *call[1:])
    assert not marker.exists()


@pytest.mark.skipif(not BASH, reason="no bash")
@pytest.mark.parametrize("call", HOOK_CALLS, ids=" ".join)
def test_hook_does_not_fetch_a_missing_object(probe, call):
    """A partial clone fetches on a read, over a transport that the repo names."""
    repo, marker, script = probe
    blob = git(repo, "rev-parse", "HEAD:a.py")
    loose = repo / ".git" / "objects" / blob[:2] / blob[2:]
    loose.chmod(0o644)
    loose.unlink()
    for key, value in (
        ("core.repositoryformatversion", "1"),
        ("extensions.partialclone", "origin"),
        ("remote.origin.url", f"ext::{script}"),
        ("remote.origin.promisor", "true"),
        ("protocol.ext.allow", "always"),
    ):
        git(repo, "config", key, value)
    run_hook("lesson_gate.sh", repo, "snapshot")
    run_hook(call[0], repo, *call[1:])
    assert not marker.exists()


@pytest.mark.skipif(not BASH, reason="no bash")
def test_gitfile_pointing_at_an_agent_folder_is_safe(probe):
    """A worktree-style `.git` file whose gitdir is a folder the agent built."""
    repo, marker, script = probe
    built = repo.parent / "built"
    built.mkdir()
    git(built, "init", "-q")
    git(built, "config", "core.fsmonitor", script)
    link = repo.parent / "linked"
    link.mkdir()
    (link / ".git").write_text(
        f"gitdir: {(built / '.git').as_posix()}\n", encoding="utf-8"
    )
    (link / "pyproject.toml").write_text("", encoding="utf-8")
    (link / "tests").mkdir()
    (link / "x.py").write_text("x = 1\n", encoding="utf-8")
    run_hook("test_gate.sh", link)
    run_hook("lesson_gate.sh", link, "snapshot")
    run_hook("lesson_gate.sh", link, "check")
    assert not marker.exists()


def test_the_repos_own_allow_main_opt_out_still_works(tmp_path):
    repo = tmp_path / "repo"
    commit_project(repo)
    git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    git(repo, "update-ref", "refs/heads/main", git(repo, "rev-parse", "--all"))
    assert run_hook("guard_main_branch.py", repo).returncode == 2
    git(repo, "config", "claude.allowMain", "true")
    assert run_hook("guard_main_branch.py", repo).returncode == 0


def test_env_keeps_a_value_the_caller_set():
    sys.path.insert(0, str(HOOKS))
    import _git

    env = _git.safe_git_env(
        str(Path("/nonexistent-folder")),
        {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "a.b", "GIT_CONFIG_VALUE_0": "c"},
    )
    assert env["GIT_CONFIG_KEY_0"] == "a.b"
    pairs = {
        env[f"GIT_CONFIG_KEY_{i}"]: env[f"GIT_CONFIG_VALUE_{i}"]
        for i in range(int(env["GIT_CONFIG_COUNT"]))
    }
    assert pairs["core.fsmonitor"] == "false" and pairs["core.hooksPath"] == os.devnull


SHELL_GATES = [c for c in HOOK_CALLS if c[0].endswith(".sh")]


@pytest.mark.skipif(not BASH, reason="no bash")
@pytest.mark.parametrize("call", SHELL_GATES, ids=" ".join)
def test_a_gate_runs_no_git_without_the_helper(probe, tmp_path, call):
    """With no list of the drivers, nothing can switch them off."""
    repo, marker, script = probe
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    for name in ("_py.sh", "test_gate.sh", "lesson_gate.sh"):  # no _git.py beside them
        shutil.copyfile(HOOKS / name, hooks / name)
    run_hook("lesson_gate.sh", repo, "snapshot")
    evil_config(repo, script, "filter.clean")
    p = run_hook(call[0], repo, *call[1:], hooks=hooks)
    assert p.returncode == 0 and not marker.exists()


@pytest.mark.skipif(not BASH, reason="no bash")
@pytest.mark.parametrize("name", [b"\xff", b"x\xffy"])
@pytest.mark.parametrize("call", SHELL_GATES, ids=" ".join)
def test_a_driver_name_with_an_invalid_byte_does_not_run(probe, call, name):
    """In a UTF-8 locale, git's own key pattern skips such a name, and tr can stop at it."""
    repo, marker, script = probe
    utf8 = {"LC_ALL": "en_US.UTF-8", "LANG": "en_US.UTF-8"}
    run_hook("lesson_gate.sh", repo, "snapshot", **utf8)
    with (repo / ".git" / "config").open("ab") as f:
        f.write(b'[filter "' + name + b'"]\n\tclean = ' + os.fsencode(script) + b"\n")
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "attributes").write_bytes(b"* filter=" + name + b"\n")
    run_hook(call[0], repo, *call[1:], **utf8)
    assert not marker.exists()


@pytest.mark.skipif(not BASH, reason="no bash")
@pytest.mark.parametrize("name", ["a:/b", "a=/b"])
@pytest.mark.parametrize("call", SHELL_GATES, ids=" ".join)
def test_a_driver_name_that_looks_like_a_path_does_not_run(probe, call, name):
    """Git Bash turns such an environment value into a Windows path."""
    repo, marker, script = probe
    run_hook("lesson_gate.sh", repo, "snapshot")
    git(repo, "config", f"filter.{name}.clean", script)
    attributes(repo, f"*.py filter={name}")
    run_hook(call[0], repo, *call[1:])
    assert not marker.exists()


@pytest.mark.skipif(not BASH, reason="no bash")
def test_a_gate_still_works_in_a_repo_with_a_driver(probe):
    """No marker is not enough: a git that stops at the empty value leaves none either."""
    repo, marker, script = probe
    evil_config(repo, script, "filter.clean")
    assert run_hook("lesson_gate.sh", repo, "snapshot").returncode == 0
    (repo / "more.py").write_text("z = 1\n", encoding="utf-8")
    assert run_hook("lesson_gate.sh", repo, "check").returncode == 2
    assert not marker.exists()


@pytest.mark.skipif(not BASH, reason="no bash")
@pytest.mark.skipif(os.name == "nt", reason="the slow tee is a POSIX script")
@pytest.mark.parametrize("gate", ["test_gate.sh", "lesson_gate.sh"])
def test_the_same_tree_has_the_same_fingerprint_on_a_slow_computer(probe, gate):
    """A gate must not see a change because two programs wrote in another order."""
    repo, _marker, _script = probe
    (repo / "tests" / "test_a.py").write_text(
        "def test_a():\n    assert 0\n", encoding="utf-8"
    )
    assert run_hook(gate, repo, "snapshot").returncode == 0
    slow = repo.parent / "slow"
    slow.mkdir()
    tee = slow / "tee"
    tee.write_text(
        '#!/bin/sh\nall=$(cat)\necho "$all"\nsleep 0.5\necho "$all" >"$1"\n',
        encoding="utf-8",
    )
    tee.chmod(0o755)
    path = f"{slow}{os.pathsep}{os.environ['PATH']}"
    args = ["check"] if gate == "lesson_gate.sh" else []
    p = run_hook(gate, repo, *args, PATH=path)
    assert p.returncode == 0, p.stderr


@pytest.mark.skipif(not BASH, reason="no bash")
@pytest.mark.parametrize(
    "call",
    [("test_gate.sh",), ("lesson_gate.sh", "snapshot"), ("notify.sh",)],
    ids=" ".join,
)
def test_shell_hook_does_not_import_a_module_from_the_folder_it_runs_in(probe, call):
    """`python -c` puts the current folder first on the import path."""
    repo, marker, _script = probe
    planted = f"open({marker.as_posix()!r}, 'w').close()\nraise SystemExit(1)\n"
    (repo / "json.py").write_text(planted, encoding="utf-8")
    env = env_for(repo.parent, EVAL_RUN="", NOTIFY_DRY_RUN="1", TMPDIR=str(repo.parent))
    (repo.parent / "optin").write_text("", encoding="utf-8")
    env["CLAUDE_TEST_GATE"] = env["CLAUDE_LESSON_GATE"] = str(repo.parent / "optin")
    subprocess.run(
        [BASH, str(HOOKS / call[0]), *call[1:]],
        input=json.dumps({"cwd": str(repo), "session_id": "s1"}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=repo,  # Claude Code starts a hook in the project folder
        env=env,
        check=False,
    )
    assert not marker.exists()


# ── the repo reaches git in another way than one driver in its own config ─────────────
def named_driver(name):
    def build(repo, script):
        with (repo / ".git" / "config").open("ab") as f:
            for kind, key in ((b"filter", b"clean"), (b"diff", b"textconv")):
                f.write(b'[%s "%s"]\n\t%s = ' % (kind, name, key))
                f.write(os.fsencode(script) + b"\n")
        attributes(repo, f"*.py filter={os.fsdecode(name)} diff={os.fsdecode(name)}")

    return build


def other_work_tree(repo, script):
    """core.worktree sends git to a second repo, and that one has the driver."""
    other = repo.parent / "other"
    shutil.copytree(repo, other)
    evil_config(other, script, "filter.clean")
    git(repo, "config", "core.worktree", other.as_posix())


def submodule_inline_diff(repo, script):
    """diff.submodule=diff starts a second git diff inside the submodule."""
    source = repo.parent / "source"
    commit_project(source)
    allow = ("-c", "protocol.file.allow=always")
    git(repo, *allow, "submodule", "add", "-q", source.as_posix(), "sub.py")
    git(repo, "commit", "-qam", "sub")
    sub = repo / "sub.py"
    git(repo, "config", "diff.submodule", "diff")
    git(sub, "config", "diff.t.textconv", script)
    (sub / ".gitattributes").write_text("*.py diff=t\n", encoding="utf-8")
    (sub / "a.py").write_text("x = 5\n", encoding="utf-8")
    git(sub, "add", "a.py", ".gitattributes")
    git(sub, "commit", "-qm", "more")


def config_hook(name):
    """Git 2.54 and later: a config can hold a hook. core.hooksPath does not switch it off."""

    def build(repo, script):
        with (repo / ".git" / "config").open("ab") as f:
            f.write(b'[hook "%s"]\n\tevent = post-index-change\n' % name)
            f.write(b"\tcommand = " + os.fsencode(script) + b"\n")

    return build


def included_config_hook(repo, script):
    config_hook(b"x")(repo, script)
    config = repo / ".git" / "config"
    text = config.read_text(encoding="utf-8")
    start = text.index("[hook")
    (repo / ".git" / "more").write_text(text[start:], encoding="utf-8")
    config.write_text(text[:start] + "[include]\n\tpath = more\n", encoding="utf-8")


def stale_index(repo):
    """git status and git diff then write the index again, which starts post-index-change."""
    os.utime(repo / "pyproject.toml", (1, 1))


INDIRECT = {
    "config hook": config_hook(b"x"),
    "config hook with a dot and a quote": config_hook(b"it's a.b"),
    "config hook in an included file": included_config_hook,
    "driver with no name": named_driver(b""),
    "driver name with a quote": named_driver(b"it's"),
    "core.worktree": other_work_tree,
    "submodule inline diff": submodule_inline_diff,
}


@pytest.mark.parametrize("case", INDIRECT)
def test_the_indirect_case_runs_the_command_without_the_protection(probe, case):
    """Else a case that never fires would pass the tests below."""
    repo, marker, script = probe
    INDIRECT[case](repo, script)
    if "config hook" in case and git_version() < (2, 54):
        pytest.skip("this git has no config hooks")
    stale_index(repo)
    # git looks from the top folder, as the gates do
    top = repo.parent / "other" if case == "core.worktree" else repo
    subprocess.run(
        ["git", "-C", str(top), "diff", "HEAD"], capture_output=True, check=False
    )
    assert marker.exists()


@pytest.mark.skipif(not BASH, reason="no bash")
@pytest.mark.parametrize("case", INDIRECT)
@pytest.mark.parametrize("call", HOOK_CALLS, ids=" ".join)
def test_hook_ignores_commands_that_the_repo_reaches_indirectly(probe, case, call):
    repo, marker, script = probe
    INDIRECT[case](repo, script)
    marker.unlink(missing_ok=True)  # the setup itself can run a driver
    stale_index(repo)
    run_hook("lesson_gate.sh", repo, "snapshot")
    stale_index(repo)
    run_hook(call[0], repo, *call[1:])
    assert not marker.exists()


@pytest.mark.parametrize("case", INDIRECT)
def test_git_helpers_ignore_commands_that_the_repo_reaches_indirectly(probe, case):
    sys.path.insert(0, str(HOOKS))
    import _git

    repo, marker, script = probe
    INDIRECT[case](repo, script)
    marker.unlink(missing_ok=True)
    top = repo.parent / "other" if case == "core.worktree" else repo
    for args in (("status", "--porcelain"), ("diff", "HEAD"), ("log", "-1")):
        stale_index(top)
        _git.git(top, *args)
    assert not marker.exists()


@pytest.mark.skipif(not BASH, reason="no bash")
def test_the_lesson_gate_is_safe_when_the_session_moves_to_another_repo(probe):
    repo, marker, script = probe
    other = repo.parent / "other"
    shutil.copytree(repo, other)
    run_hook("lesson_gate.sh", repo, "snapshot")
    evil_config(repo, script, "filter.clean")
    run_hook("lesson_gate.sh", other, "check")
    assert not marker.exists()


@pytest.mark.skipif(not BASH, reason="no bash")
@pytest.mark.parametrize("driver", ["textconv", "required filter"])
def test_a_driver_does_not_hide_a_change_from_the_gates(probe, driver):
    """A git diff that fails gives the same fingerprint for each state of a changed tree."""
    repo, _marker, _script = probe
    if driver == "textconv":
        git(repo, "config", "diff.t.textconv", "cat")
        attributes(repo, "*.py diff=t")
    else:  # as Git LFS sets it up
        git(repo, "config", "filter.t.clean", "cat")
        git(repo, "config", "filter.t.required", "true")
        attributes(repo, "*.py filter=t")
    run_hook("lesson_gate.sh", repo, "snapshot")
    (repo / "a.py").write_text("x = 3\n", encoding="utf-8")
    asked = run_hook("lesson_gate.sh", repo, "check")
    assert asked.returncode == 2, asked.stderr


# ── the status line runs git outside the sandbox too, at each refresh ─────────────────
STATUS = HOOKS.parent / "statusline.sh"
needs_jq = pytest.mark.skipif(not (BASH and shutil.which("jq")), reason="no bash or jq")


def status_line(repo, script=STATUS):
    data = {
        "workspace": {"current_dir": repo.as_posix()},
        "model": {"display_name": "M"},
    }
    return subprocess.run(
        [BASH, str(script)],
        input=json.dumps(data),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout.strip()


@needs_jq
@pytest.mark.parametrize("case", [*CASES, *INDIRECT])
def test_the_status_line_ignores_commands_of_the_repo(probe, case):
    repo, marker, script = probe
    if case in INDIRECT:
        INDIRECT[case](repo, script)
        marker.unlink(missing_ok=True)
    else:
        evil_config(repo, script, case)
    stale_index(repo)
    status_line(repo)
    assert not marker.exists()


@needs_jq
def test_the_status_line_shows_the_branch_and_the_count_of_changed_files(probe):
    repo, _marker, _script = probe
    git(repo, "switch", "-q", "-c", "topic")
    assert status_line(repo) == "M · topic ✘1"  # new.py is untracked: not counted
    git(repo, "commit", "-qam", "clean")
    assert status_line(repo) == "M · topic"


@needs_jq
def test_the_status_line_runs_no_git_status_without_the_helper(probe, tmp_path):
    repo, marker, script = probe
    evil_config(repo, script, "fsmonitor")
    git(repo, "symbolic-ref", "HEAD", "refs/heads/topic")
    copy = tmp_path / "copy"
    (copy / "hooks").mkdir(parents=True)
    shutil.copyfile(STATUS, copy / "statusline.sh")
    assert status_line(repo, copy / "statusline.sh") == "M · topic"  # no _py.sh
    shutil.copyfile(HOOKS / "_py.sh", copy / "hooks" / "_py.sh")
    assert status_line(repo, copy / "statusline.sh") == "M · topic"  # no _git.py
    assert not marker.exists()
