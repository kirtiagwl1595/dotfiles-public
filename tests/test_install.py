"""install.py on a fake home: it adds, never removes the user's own values, and asks before
it replaces a weaker safety value. --check changes nothing."""

import json
import os
import subprocess
import sys

import pytest
from hookrun import ROOT, env_for
from installrun import clone, fake_claude, left_over

INSTALL = ROOT / "install.py"
SANDBOX_OS = sys.platform != "win32"


def install(home, *args, answers="", path_prefix=None, script=INSTALL):
    env = env_for(home=home)
    env.pop("GIT_CONFIG_GLOBAL", None)
    if path_prefix:
        env["PATH"] = str(path_prefix) + os.pathsep + env["PATH"]
    p = subprocess.run(
        [sys.executable, str(script), *args],
        input=answers,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    return p.returncode, p.stdout + p.stderr


def full(home, answers=""):
    # --skip-tools: an answer meant for a settings question must never start a real install
    return install(home, "--skip-plugin", "--skip-tools", answers=answers)


def settings(home):
    return json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))


def write_settings(home, data):
    (home / ".claude").mkdir(exist_ok=True)
    (home / ".claude" / "settings.json").write_text(json.dumps(data), encoding="utf-8")


def files_in(home):
    return left_over(home)


# ── private terms and the ignore file ───────────────────────────────────────
@pytest.mark.parametrize(
    "text, shown",
    [
        (None, "blocks nothing"),
        ("# only a comment\nOldName => NewName\n", "warning"),
        ("# one term per line\nacme-corp\nother-corp\n", "2 to block"),
    ],
)
def test_check_says_how_many_private_terms_the_guard_blocks(tmp_path, text, shown):
    if text is not None:
        path = tmp_path / ".config" / "claude" / "private-terms.txt"
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    code, out = install(tmp_path, "--check", "--skip-plugin", "--only", "settings")
    assert code == 0, out
    assert shown in out
    assert not [w for w in ("acme-corp", "other-corp", "OldName") if w in out]


def test_check_warns_when_it_cannot_read_the_private_terms(tmp_path):
    path = tmp_path / ".config" / "claude" / "private-terms.txt"
    path.mkdir(parents=True)  # a folder: reading it fails on every OS, also as root
    code, out = install(tmp_path, "--check", "--skip-plugin", "--only", "settings")
    assert code == 0, out
    assert "warning" in out and "cannot read" in out


@pytest.mark.skipif(not SANDBOX_OS, reason="native Windows has no sandbox")
@pytest.mark.parametrize("own", [None, "~/my-ignore"])
def test_the_sandbox_can_read_the_ignore_file_that_git_uses(tmp_path, own):
    if own:
        (tmp_path / ".gitconfig").write_text(
            f"[core]\n\texcludesFile = {own}\n", encoding="utf-8"
        )
    assert full(tmp_path)[0] == 0
    used = git_global(tmp_path, "--get", "core.excludesFile")
    assert used == (own or used) and used
    assert used in settings(tmp_path)["sandbox"]["filesystem"]["allowRead"]


def test_the_global_ignore_file_covers_the_worktrees_of_claude(tmp_path):
    """Else `git add -A` stages a worktree as an embedded repo."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    ignore = (ROOT / "git" / "gitignore_global").as_posix()
    check = ["check-ignore", "-q", ".claude/worktrees/topic/a.txt"]
    subprocess.run(
        ["git", "-C", str(tmp_path), "-c", f"core.excludesFile={ignore}", *check],
        check=True,
    )


# ── --check ─────────────────────────────────────────────────────────────────
def test_check_changes_nothing(tmp_path):
    code, out = install(tmp_path, "--check", "--skip-plugin")
    assert code == 0, out
    # Only what install.py manages: Apple's /usr/bin shims cache to ~/Library on their own
    assert not (tmp_path / ".claude").exists()
    assert not (tmp_path / ".gitconfig").exists()
    assert "CLAUDE.md" in out and "settings.json" in out and ".gitconfig" in out


def test_check_reports_a_weaker_value_and_keeps_it(tmp_path):
    write_settings(tmp_path, {"permissions": {"defaultMode": "auto"}})
    code, out = install(tmp_path, "--check", "--skip-plugin")
    assert code == 0, out
    assert "permissions.defaultMode" in out
    assert settings(tmp_path) == {"permissions": {"defaultMode": "auto"}}


def test_check_names_each_tool_and_a_fix(tmp_path):
    out = install(tmp_path, "--check", "--skip-plugin")[1]
    for tool in ("git", "bash", "python", "claude"):
        assert tool in out.lower()


# ── CLAUDE.md ───────────────────────────────────────────────────────────────
def test_rules_are_imported_at_the_top_and_own_text_stays(tmp_path):
    (tmp_path / ".claude").mkdir()
    own = tmp_path / ".claude" / "CLAUDE.md"
    own.write_text("# My rules\nBe brief.\n", encoding="utf-8")
    assert full(tmp_path)[0] == 0
    lines = own.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("@") and lines[0].endswith("claude/CLAUDE.md")
    assert lines[1].startswith("@") and lines[1].endswith("claude/CLAUDE.style.md")
    assert "Be brief." in lines
    for line in lines[:2]:
        assert os.path.isfile(os.path.expanduser(line[1:])), line


def test_second_run_changes_nothing(tmp_path):
    assert full(tmp_path)[0] == 0
    before = {
        p: (tmp_path / p).read_bytes()
        for p in files_in(tmp_path)
        if (tmp_path / p).is_file()
    }
    assert full(tmp_path)[0] == 0
    after = {
        p: (tmp_path / p).read_bytes()
        for p in files_in(tmp_path)
        if (tmp_path / p).is_file()
    }
    assert before == after


# ── settings ────────────────────────────────────────────────────────────────
def test_settings_merge_keeps_own_values_and_adds_the_baseline(tmp_path):
    write_settings(
        tmp_path, {"model": "x", "permissions": {"allow": ["Read(./docs/**)"]}}
    )
    assert full(tmp_path)[0] == 0
    s = settings(tmp_path)
    assert s["model"] == "x"
    assert "Read(./docs/**)" in s["permissions"]["allow"]
    assert s["permissions"]["defaultMode"] == "default"
    assert "disableAutoMode" not in s["permissions"]
    assert "Read(~/.ssh/**)" in s["permissions"]["deny"]
    assert ("sandbox" in s) is SANDBOX_OS


@pytest.mark.parametrize(
    "answer, expected", [("y\n", "default"), ("n\n", "auto"), ("", "auto")]
)
def test_weaker_mode_is_replaced_only_on_yes(tmp_path, answer, expected):
    write_settings(tmp_path, {"permissions": {"defaultMode": "auto"}})
    assert full(tmp_path, answers=answer)[0] == 0
    assert settings(tmp_path)["permissions"]["defaultMode"] == expected


def test_check_reports_auto_mode_off_from_an_old_install_and_keeps_it(tmp_path):
    write_settings(tmp_path, {"permissions": {"disableAutoMode": "disable"}})
    code, out = install(tmp_path, "--check", "--skip-plugin")
    assert code == 0, out
    assert "retired" in out and "disableAutoMode" in out
    assert settings(tmp_path)["permissions"]["disableAutoMode"] == "disable"


@pytest.mark.parametrize(
    "answer, removed", [("y\n", True), ("n\n", False), ("", False)]
)
def test_auto_mode_off_from_an_old_install_is_removed_only_on_yes(
    tmp_path, answer, removed
):
    # The only question in this run: the merged baseline has no weaker value
    write_settings(tmp_path, {"permissions": {"disableAutoMode": "disable"}})
    assert full(tmp_path, answers=answer)[0] == 0
    perms = settings(tmp_path)["permissions"]
    assert ("disableAutoMode" not in perms) is removed


def test_allow_entry_that_skips_a_question_is_removed_on_yes(tmp_path):
    # Mac/Linux: gh runs outside the sandbox. Windows: no sandbox, so every Bash allow
    write_settings(
        tmp_path, {"permissions": {"allow": ["Bash(gh pr view:*)", "Read(x)"]}}
    )
    code, out = full(tmp_path, answers="y\n" * 5)
    assert code == 0, out
    allow = settings(tmp_path)["permissions"]["allow"]
    assert "Bash(gh pr view:*)" not in allow
    assert "Read(x)" in allow


def test_broken_settings_file_stops_with_a_message(tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text("{not json", encoding="utf-8")
    code, out = full(tmp_path)
    assert code != 0
    assert "settings.json" in out and "Traceback" not in out


# ── git ─────────────────────────────────────────────────────────────────────
def git_global(home, *args):
    env = env_for(home=home)
    env.pop("GIT_CONFIG_GLOBAL", None)
    p = subprocess.run(
        ["git", "config", "--includes", "--global", *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return p.stdout.strip()


def test_git_include_goes_on_top_so_own_values_win(tmp_path):
    (tmp_path / ".gitconfig").write_text("[pull]\n\trebase = false\n", encoding="utf-8")
    assert full(tmp_path)[0] == 0
    text = (tmp_path / ".gitconfig").read_text(encoding="utf-8")
    assert text.lstrip().startswith("[include]")
    assert "rebase = false" in text
    assert git_global(tmp_path, "--get", "pull.rebase") == "false"
    assert git_global(tmp_path, "--get", "init.defaultBranch") == "main"
    assert git_global(tmp_path, "--get", "core.excludesFile").endswith(
        "git/gitignore_global"
    )


def test_git_identity_is_never_set(tmp_path):
    assert full(tmp_path)[0] == 0
    text = (tmp_path / ".gitconfig").read_text(encoding="utf-8")
    assert "[user]" not in text and "credential" not in text


def test_own_excludes_file_is_kept(tmp_path):
    (tmp_path / ".gitconfig").write_text(
        "[core]\n\texcludesFile = ~/my-ignore\n", encoding="utf-8"
    )
    code, out = full(tmp_path)
    assert code == 0
    assert git_global(tmp_path, "--get", "core.excludesFile") == "~/my-ignore"
    assert "excludesFile" in out


# ── plugin ──────────────────────────────────────────────────────────────────
def test_plugin_is_added_from_the_clone(tmp_path):
    bin_dir, log = fake_claude(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    code, out = install(home, "--skip-tools", path_prefix=bin_dir)
    assert code == 0, out
    calls = log.read_text(encoding="utf-8").splitlines()
    assert f"plugin marketplace add {(ROOT / 'claude').as_posix()}" in calls
    assert "plugin install safe-lean@dotfiles-public" in calls


INSTALLED = "dotfiles-public safe-lean@dotfiles-public"


def cached_version(home, version):
    (home / ".claude/plugins/cache/dotfiles-public/safe-lean" / version).mkdir(
        parents=True
    )


PLUGIN_VERSION = json.loads(
    (ROOT / "claude/.claude-plugin/plugin.json").read_text(encoding="utf-8")
)["version"]


@pytest.mark.parametrize("answer, updated", [("y\n", True), ("", False)])
def test_an_old_plugin_copy_is_updated_on_yes(tmp_path, answer, updated):
    # Claude Code runs a cached copy per version: a git pull alone keeps the old one
    bin_dir, log = fake_claude(tmp_path, INSTALLED)
    home = tmp_path / "home"
    home.mkdir()
    cached_version(home, "0.0.1")
    code, out = install(
        home,
        "--skip-tools",
        answers=answer,
        path_prefix=bin_dir,
    )
    assert code == 0, out
    assert (
        "plugin update safe-lean@dotfiles-public" in log.read_text(encoding="utf-8")
    ) is updated


def test_the_current_plugin_copy_is_not_updated(tmp_path):
    bin_dir, log = fake_claude(tmp_path, INSTALLED)
    home = tmp_path / "home"
    home.mkdir()
    cached_version(home, PLUGIN_VERSION)
    code, out = install(
        home,
        "--skip-tools",
        answers="y\n",
        path_prefix=bin_dir,
    )
    assert code == 0, out
    assert "plugin update" not in log.read_text(encoding="utf-8")


def test_check_names_the_plugin_update_and_runs_nothing(tmp_path):
    bin_dir, log = fake_claude(tmp_path, INSTALLED)
    home = tmp_path / "home"
    home.mkdir()
    cached_version(home, "0.0.1")
    code, out = install(
        home,
        "--check",
        "--skip-tools",
        path_prefix=bin_dir,
    )
    assert code == 0, out
    assert "claude plugin update safe-lean@dotfiles-public" in out
    assert "plugin update" not in log.read_text(encoding="utf-8")


def test_a_new_version_in_the_clone_updates_an_installed_0_3_0(tmp_path):
    repo = clone(tmp_path)
    manifest = repo / "claude/.claude-plugin/plugin.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    manifest.write_text(json.dumps({**data, "version": "99.0.0"}), encoding="utf-8")
    bin_dir, log = fake_claude(tmp_path, INSTALLED)
    home = tmp_path / "home"
    home.mkdir()
    cached_version(home, "0.3.0")
    code, out = install(
        home,
        "--only",
        "plugin",
        answers="y\n",
        path_prefix=bin_dir,
        script=repo / "install.py",
    )
    assert code == 0, out
    assert "99.0.0" in out
    assert "plugin update safe-lean@dotfiles-public" in log.read_text(encoding="utf-8")


# ── retired plugins ─────────────────────────────────────────────────────────
RETIRED = "addy-picks@dotfiles-public"
# The user's own plugins: the same name elsewhere, and names that only contain it
OWN = ("addy-picks@other-market", f"my-{RETIRED}", f"{RETIRED}-fork")


def retire(tmp_path, installed, *args, answers="", uninstall_exit=0):
    """(output, claude calls) with a claude that lists `installed`."""
    home = tmp_path / "home"
    home.mkdir()
    listed = "\n".join(
        f"  ❯ {p}" for p in ("safe-lean@dotfiles-public", "dotfiles-public", *installed)
    )
    bin_dir, log = fake_claude(tmp_path, listed, uninstall_exit)
    code, out = install(
        home, "--only", "plugin", *args, answers=answers, path_prefix=bin_dir
    )
    assert code == 0, out
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return out, calls


def uninstalls(calls):
    return [c for c in calls if "uninstall" in c]


def test_a_retired_plugin_is_uninstalled_on_yes_and_your_own_stay(tmp_path):
    out, calls = retire(tmp_path, [RETIRED, *OWN], answers="y\ny\ny\n")
    assert uninstalls(calls) == [f"plugin uninstall {RETIRED}"], out


@pytest.mark.parametrize(
    "installed, args, answers",
    [
        ([RETIRED], (), ""),  # no terminal: No
        ([RETIRED], (), "n\n"),
        ([RETIRED], ("--check",), "y\n"),
        ([RETIRED], ("--skip-plugin",), "y\n"),
        (list(OWN), (), "y\n"),
    ],
    ids=["no-terminal", "no", "check", "skip-plugin", "only-your-own"],
)
def test_nothing_is_uninstalled(tmp_path, installed, args, answers):
    out, calls = retire(tmp_path, installed, *args, answers=answers)
    assert not uninstalls(calls), out
    if "--check" in args:
        assert RETIRED in out


def test_a_failed_uninstall_is_named_and_the_install_goes_on(tmp_path):
    out, _ = retire(tmp_path, [RETIRED], answers="y\n", uninstall_exit=1)
    assert "failed" in out and "uninstall says no" in out


# ── path-scoped rules ───────────────────────────────────────────────────────
RULE = "---\npaths:\n  - '**/*.zz'\n---\nshared rule\n"


@pytest.fixture
def rules_clone(tmp_path):
    """(home, run) for a clone with its own rules file."""
    repo, home = clone(tmp_path), tmp_path / "home"
    home.mkdir()
    (repo / "claude" / "rules").mkdir(exist_ok=True)
    (repo / "claude" / "rules" / "zz-test.md").write_text(RULE, encoding="utf-8")

    def run(*args, answers=""):
        code, out = install(
            home, "--only", "rules", *args, answers=answers, script=repo / "install.py"
        )
        assert code == 0, out
        return out

    return home, run


def test_a_rules_file_lands_in_the_rules_folder(rules_clone):
    home, run = rules_clone
    run()
    target = home / ".claude" / "rules" / "zz-test.md"
    assert target.read_text(encoding="utf-8") == RULE
    assert "changed" not in run()


def test_check_names_the_rules_file_and_writes_nothing(rules_clone):
    home, run = rules_clone
    assert "zz-test.md" in run("--check")
    assert not (home / ".claude").exists()


@pytest.mark.parametrize("answer, replaced", [("", False), ("y\n", True)])
def test_your_own_rules_file_is_replaced_only_on_yes(rules_clone, answer, replaced):
    home, run = rules_clone
    folder = home / ".claude" / "rules"
    folder.mkdir(parents=True)
    (folder / "zz-test.md").write_text("mine\n", encoding="utf-8")
    (folder / "own.md").write_text("only mine\n", encoding="utf-8")
    run(answers=answer)
    text = (folder / "zz-test.md").read_text(encoding="utf-8")
    assert text == (RULE if replaced else "mine\n")
    assert (folder / "own.md").read_text(encoding="utf-8") == "only mine\n"
    if replaced:
        assert (folder / "zz-test.md.bak").read_text(encoding="utf-8") == "mine\n"
