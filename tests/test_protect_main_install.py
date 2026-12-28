"""The protect-main step of install.py: it asks, it writes its own include file, and it never
leaves Git with an included file that a sandboxed command may not read."""

import json
import shutil
import subprocess
import sys

import pytest
from hookrun import ROOT, env_for
from installrun import clone, home_of, left_over, run_install
from protect_main_helpers import (
    INSTALL,
    SCRIPT,
    WIN,
    link_folder,
    needs_config_hooks,
)

TARGET = ".config/claude/protect-main.gitconfig"
INCLUDE = "~/" + TARGET


def session(home, **change):
    """The values of a process with this HOME and only the config files in it."""
    values = env_for(home=home, **change)
    values.pop("GIT_CONFIG_GLOBAL", None)
    return values


def step(home, *args, answers="y\n", script=None):
    """`--only protect-main`, from this checkout or from the install.py of another clone."""
    if script is None:
        return run_install(home, "--only", "protect-main", *args, answers=answers)
    p = subprocess.run(
        [sys.executable, str(script), "--skip-tools", "--skip-plugin"]
        + ["--only", "protect-main", *args],
        input=answers,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=session(home),
        check=False,
        timeout=60,
    )
    return p.returncode, p.stdout + p.stderr


def both(home, answers="y\n"):
    """The settings step, then the hook step, as a full run orders them."""
    return run_install(
        home, "--only", "settings", "--only", "protect-main", answers=answers
    )


def reads(home):
    text = (home / ".claude" / "settings.json").read_text(encoding="utf-8")
    return json.loads(text)["sandbox"]["filesystem"]["allowRead"]


def git(home, cwd, *args, **change):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=session(home, GIT_CONFIG_NOSYSTEM="1", **change),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=60,
    )


WHO = ("-c", "user.name=t", "-c", "user.email=t@example.com")


def commit_in_claude(home, tmp_path):
    """A commit on the main of a repo that has one, as a Claude session makes it."""
    repo = tmp_path / "repo"
    assert git(home, tmp_path, "init", "-q", "-b", "main", "repo").returncode == 0
    empty = (*WHO, "commit", "-q", "--allow-empty", "-m")
    first = git(home, repo, *empty, "first")
    assert first.returncode == 0, first.stderr
    return git(home, repo, *empty, "x", CLAUDECODE="1", PROTECT_MAIN_IN_TEMP="1")


def files_of(home):
    return {p: (home / p).read_bytes() for p in left_over(home) if (home / p).is_file()}


def a_clone(tmp_path, name):
    """A clone with its git folder, in a folder called `name`."""
    top = tmp_path / name
    top.mkdir()
    repo = clone(top)
    shutil.copytree(ROOT / "git", repo / "git")
    return repo


# ── install ─────────────────────────────────────────────────────────────────
def test_it_is_the_last_step():
    # A new question must not take the answer of an older one
    assert INSTALL.STEPS[-1] == "protect-main"


@needs_config_hooks
def test_yes_writes_the_include_and_git_then_refuses(tmp_path):
    home = home_of(tmp_path)
    own = "[pull]\n\trebase = false\n"
    (home / ".gitconfig").write_text(own, encoding="utf-8")
    code, out = both(home)
    assert code == 0, out
    text = (home / ".gitconfig").read_text(encoding="utf-8")
    assert text.startswith(f"[include]\n\tpath = {INCLUDE}\n") and text.endswith(own)
    assert (home / ".gitconfig.bak").read_text(encoding="utf-8") == own
    assert SCRIPT.as_posix() in (home / TARGET).read_text(encoding="utf-8")
    assert "hook.protect-main" not in text  # the sections are in the include only
    p = commit_in_claude(home, tmp_path)
    assert p.returncode != 0 and "protect-main: refused" in p.stderr, p.stderr


@needs_config_hooks
@pytest.mark.parametrize("answer", ["n\n", ""], ids=["no", "no-terminal"])
def test_without_a_yes_git_is_not_touched(tmp_path, answer):
    home = home_of(tmp_path)
    code, out = both(home, answer)
    assert code == 0, out
    assert not (home / TARGET).exists() and not (home / ".gitconfig").exists()


@needs_config_hooks
def test_check_says_not_installed_and_writes_nothing(tmp_path):
    home = home_of(tmp_path)
    code, out = step(home, "--check")
    assert code == 0, out
    assert "not installed" in out
    assert left_over(home) == []


@needs_config_hooks
def test_check_says_active_and_a_second_run_changes_nothing(tmp_path):
    home = home_of(tmp_path)
    assert both(home)[0] == 0
    before = files_of(home)
    for args in (("--check",), ()):
        code, out = step(home, *args)
        assert code == 0, out
        assert "main is protected" in out and "[y/N]" not in out
    assert files_of(home) == before


# ── the sandbox ─────────────────────────────────────────────────────────────
def test_the_settings_step_lets_the_sandbox_read_the_hook(tmp_path):
    home = home_of(tmp_path)
    code, out = run_install(home, "--only", "settings")
    assert code == 0, out
    if WIN:  # no sandbox
        text = (home / ".claude/settings.json").read_text(encoding="utf-8")
        assert "sandbox" not in json.loads(text)
    else:
        assert INCLUDE in reads(home) and SCRIPT.as_posix() in reads(home)


def test_a_linked_config_folder_is_allowed_where_it_leads(tmp_path):
    home, real = home_of(tmp_path), tmp_path / "elsewhere"
    real.mkdir()
    link_folder(home / ".config", real)
    code, out = run_install(home, "--only", "settings")
    assert code == 0, out
    if not WIN:
        led = (real / "claude/protect-main.gitconfig").resolve().as_posix()
        assert led in reads(home) and INCLUDE in reads(home)


@needs_config_hooks
@pytest.mark.parametrize("partly", [False, True], ids=["no-settings", "an-entry-short"])
def test_no_include_before_the_sandbox_may_read_it(tmp_path, partly):
    home = home_of(tmp_path)
    if partly:
        (home / ".claude").mkdir()
        short = {"sandbox": {"filesystem": {"allowRead": [INCLUDE]}}}
        (home / ".claude/settings.json").write_text(json.dumps(short), encoding="utf-8")
    code, out = step(home)
    if WIN:  # no sandbox, so nothing can hide the file
        assert code == 0 and (home / TARGET).exists(), out
    else:
        assert code == 1, out
        assert "FAILED" in out and "--only settings" in out
        assert not (home / TARGET).exists() and not (home / ".gitconfig").exists()


@needs_config_hooks
def test_check_warns_when_the_read_right_is_gone(tmp_path):
    home = home_of(tmp_path)
    assert both(home)[0] == 0
    (home / ".claude/settings.json").unlink()
    code, out = step(home, "--check")
    assert code == 0, out
    assert ("main is protected" if WIN else "git can fail") in out


@needs_config_hooks
def test_git_goes_on_when_the_include_file_is_gone(tmp_path):
    home = home_of(tmp_path)
    assert both(home)[0] == 0
    (home / TARGET).unlink()
    p = commit_in_claude(home, tmp_path)
    assert (p.returncode, p.stderr) == (0, "")


# ── status ──────────────────────────────────────────────────────────────────
@needs_config_hooks
def test_check_names_a_hook_that_is_switched_off(tmp_path):
    home = home_of(tmp_path)
    assert both(home)[0] == 0
    with (home / ".gitconfig").open("a", encoding="utf-8") as f:
        f.write('[hook "protect-main-push"]\n\tenabled = false\n')
    code, out = step(home, "--check")
    assert code == 0, out
    assert "switched off" in out and "hook.protect-main-push.enabled" in out


@needs_config_hooks
def test_check_names_a_missing_script_and_no_include_is_written(tmp_path):
    repo, home = a_clone(tmp_path, "c"), home_of(tmp_path)
    (repo / "git/protect-main.sh").unlink()
    for args in (("--check",), ()):
        code, out = step(home, *args, script=repo / "install.py")
        assert code == 0, out
        assert "protect-main.sh is missing" in out
    assert left_over(home) == []


@pytest.mark.parametrize("check", [True, False], ids=["check", "install"])
def test_an_old_git_is_skipped_with_one_line(tmp_path, monkeypatch, capsys, check):
    home = home_of(tmp_path)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(INSTALL, "git_version", lambda: (2, 53))
    monkeypatch.setattr(INSTALL, "ask", lambda *a, **k: pytest.fail("it asked"))
    INSTALL.setup_protect_main(INSTALL.Report(check))
    lines = capsys.readouterr().out.splitlines()[1:]
    assert len(lines) == 1 and "Git 2.53 is older than 2.54" in lines[0]
    assert left_over(home) == []


@needs_config_hooks
@pytest.mark.parametrize("answer, moved", [("y\n", True), ("n\n", False)])
def test_a_moved_clone_is_reported_and_fixed_on_yes(tmp_path, answer, moved):
    old, new = a_clone(tmp_path, "old"), a_clone(tmp_path, "new")
    home = home_of(tmp_path)
    for repo, reply in ((old, "y\n"), (new, answer)):
        code, out = step(
            home, "--only", "settings", answers=reply, script=repo / "install.py"
        )
        assert code == 0, out
    assert "not what this clone writes" in out
    text = (home / TARGET).read_text(encoding="utf-8")
    assert ((new / "git").resolve().as_posix() in text) is moved
    assert (home / ".gitconfig").read_text(encoding="utf-8").count(INCLUDE) == 1
    assert (home / (TARGET + ".bak")).exists() is moved


# ── the clone path ──────────────────────────────────────────────────────────
# Windows allows neither " nor \ in a name
ODD = "a b's ü $HOME `x` ;#" + ("" if WIN else ' "q" \\n')


@needs_config_hooks
def test_a_clone_path_with_odd_letters_still_protects(tmp_path):
    repo, home = a_clone(tmp_path, ODD), home_of(tmp_path)
    code, out = step(home, "--only", "settings", script=repo / "install.py")
    assert code == 0, out
    p = commit_in_claude(home, tmp_path)
    assert p.returncode != 0 and "protect-main: refused" in p.stderr, p.stderr


@needs_config_hooks
def test_each_letter_of_a_path_reaches_sh_as_it_is(tmp_path):
    """Git config quoting, then sh quoting. No such file exists, so the hook prints the path."""
    home = home_of(tmp_path)
    odd = "C:/no such/a'b\"c\\n\\d $(echo no) `x` %s ü ;# ~/protect-main.sh"
    (home / ".gitconfig").write_text(INSTALL.protect_config(odd), encoding="utf-8")
    p = commit_in_claude(home, tmp_path)
    assert p.returncode == 0, p.stderr
    assert f"protect-main: cannot read {odd}, main is not protected" in p.stderr
