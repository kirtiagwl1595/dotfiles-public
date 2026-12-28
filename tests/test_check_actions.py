"""`check_actions.py REPO`: does each `uses: owner/repo@ref` of a repo exist on GitHub?

No network: the "GitHub" side is bare repos under tmp_path, given to the checker as its base URL.
"""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from hookrun import IDENTITY, ROOT, can_symlink, env_for, git

CLAUDE = ROOT / "claude"
sys.path.insert(0, str(CLAUDE))
import check_actions

# The stand-ins for a program are shell scripts
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="needs a sh script")

SHA = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture(scope="module")
def github(tmp_path_factory):
    """Bare repos at <base>/<owner>/<repo>, all with the same tags and one branch."""
    root = tmp_path_factory.mktemp("github")
    work = root / "work"
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
    (work / "f").write_text("x\n", encoding="utf-8")
    git(work, "add", "f")
    # A module fixture runs before the one that switches signing off
    own = [f"{k}=t" for k in ("user.name", "user.email")]
    own += ["commit.gpgsign=false", "tag.gpgsign=false"]
    flags = [x for setting in own for x in ("-c", setting)]
    git(work, *flags, "commit", "-qm", "x")
    for tag in ("v7", "v10.2.0", "v10.4.0", "v10.10.0-rc1", "v9.0.0"):
        git(work, *flags, "tag", tag)
    git(work, "branch", "release/v1")
    base = root / "hub"
    for name in ("acme/tool", "actions/checkout", "github/codeql-action"):
        subprocess.run(
            ["git", "clone", "-q", "--bare", str(work), str(base / name)], check=True
        )
    return str(base)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name, value in IDENTITY.items():
        monkeypatch.setenv(name, value)
    root = tmp_path / "case"
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    return root


def add(repo, text, name=".github/workflows/ci.yml"):
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-f", name)


def steps(*values):
    return "jobs:\n  a:\n    steps:\n" + "".join(f"      - uses: {v}\n" for v in values)


@pytest.fixture
def run(repo, github, capsys):
    def call(base=github, path=None):
        code = check_actions.main([str(path or repo)], base=base)
        out = capsys.readouterr()
        return code, out.out, out.err

    return call


def line(out, needle):
    (found,) = [x for x in out.splitlines() if needle in x]
    return found.strip()


def test_a_missing_tag_is_reported_with_the_newest_matching_tag(repo, run):
    add(repo, steps("acme/tool@v10"))
    code, out, _ = run()
    found = line(out, "acme/tool@v10")
    assert code == 1
    assert found.startswith("!") and "does not exist" in found
    # v10.10.0-rc1 is a pre-release, and 10.4 is newer than 10.2
    assert "newest matching tag: v10.4.0" in found
    assert ".github/workflows/ci.yml:4" in found


def test_a_missing_ref_with_no_matching_tag_gets_no_suggestion(repo, run):
    add(repo, steps("acme/tool@v11", "acme/tool@abc1234"))
    code, out, _ = run()
    assert code == 1
    assert out.count("does not exist") == 2 and "matching tag" not in out


def test_an_existing_tag_and_branch_exist_and_hint_at_a_pin(repo, run):
    add(repo, steps("acme/tool@v7", "acme/tool/sub/dir@release/v1"))
    code, out, _ = run()
    assert code == 0
    assert line(out, "acme/tool@v7").startswith("✓")
    assert "a tag can move" in line(out, "acme/tool@v7")
    assert "a branch moves" in line(out, "acme/tool/sub/dir@release/v1")


def test_no_hint_for_the_actions_and_github_owners(repo, run):
    add(repo, steps("actions/checkout@v7", "github/codeql-action/init@v7"))
    code, out, _ = run()
    assert code == 0 and "move" not in out and out.count("✓") == 2


def test_a_sha_pin_is_pinned_and_not_checked(repo, run, tmp_path):
    add(repo, steps(f"nobody/nothing@{SHA} # v1.2.3"))
    code, out, _ = run(base=str(tmp_path / "no-such-hub"))
    assert code == 0
    assert "pinned to a commit, not checked for existence" in line(out, SHA)


def test_local_actions_and_docker_images_are_skipped(repo, run):
    add(repo, steps("./.github/actions/x", "docker://alpine:3", "'./y'"))
    code, out, _ = run()
    assert code == 0 and out.strip() == "✓ no actions from other repos to check"


def test_comments_quotes_and_both_uses_forms(repo, run):
    add(
        repo,
        "jobs:\n"
        "  call:\n"
        "    uses: 'acme/tool/.github/workflows/w.yml@v7'  # reusable\n"
        "  a:\n"
        "    steps:\n"
        "      # - uses: acme/tool@commented\n"
        '      - uses: "actions/checkout@v7"\n'
        "      - name: n\n"
        "        uses: acme/tool@v9.0.0 # not @v1\n"
        "      - run: |\n"
        "          uses: acme/tool@in-a-script\n"
        "\n"
        "          - uses: acme/tool@in-a-script-too\n"
        "      - { name: f, uses: acme/tool@v10.2.0 }\n",
    )
    code, out, _ = run()
    assert code == 0, out
    assert "commented" not in out and "in-a-script" not in out
    assert out.count("✓") == 4


def test_a_form_that_is_not_read_is_reported_not_dropped(repo, run):
    add(repo, "steps:\n  - uses: >-\n      acme/tool@v7\n  - uses: *alias\n")
    code, out, _ = run()
    assert code == 2 and out.count("not checked") == 2 and "✓" not in out


@pytest.mark.parametrize(
    "value",
    [
        "acme/tool@--upload-pack=touch${IFS}ran",
        "acme/tool@-x",
        "acme/tool@v1;touch$IFS/ran",
        "acme/tool@a..b",
        "-o/tool@v1",
        "acme/..@v1",
        "acme@v1",
        "acme/tool",
        "acme/tool@${{matrix.v}}",
    ],
)
def test_a_bad_value_never_reaches_a_command(repo, run, monkeypatch, value):
    add(repo, steps(f'"{value}"'))
    asked = []
    monkeypatch.setattr(check_actions, "remote_refs", lambda *a: asked.append(a))
    code, out, _ = run()
    assert code == 2 and not asked
    assert "not checked: not a valid action reference" in out


def test_control_characters_are_not_printed(repo, run):
    add(repo, steps("acme/tool@v1\x1b[31m"))
    _, out, _ = run()
    assert "\x1b" not in out


def test_a_failed_lookup_is_neither_exists_nor_missing(repo, run, tmp_path):
    add(repo, steps("acme/tool@v7"))
    code, out, _ = run(base=str(tmp_path / "no-such-hub"))
    found = line(out, "acme/tool@v7")
    assert code == 2
    assert found.startswith("!") and "not checked" in found
    assert "exist;" not in found and "does not exist" not in found and "✓" not in out


@pytest.mark.parametrize(
    ("stderr", "reason"),
    [
        ("fatal: unable to access 'u': Could not resolve host: github.com", "network"),
        ("fatal: unable to access 'u': Failed to connect to github.com", "network"),
        (
            "fatal: could not read Username for 'u': terminal prompts disabled",
            "private",
        ),
        ("remote: Repository not found.\nfatal: repository 'u' not found", "private"),
        ("fatal: something else", "something else"),
    ],
)
def test_the_reason_of_a_failed_lookup(stderr, reason):
    assert reason in check_actions.why_failed(stderr)


def test_one_missing_beats_one_not_checked(repo, run):
    add(repo, steps("acme/tool@v11", "acme/gone@v1", "acme/tool@v7"))
    code, out, _ = run()
    assert code == 1
    assert "not checked" in line(out, "acme/gone@v1")
    assert line(out, "acme/tool@v7").startswith("✓")


def test_one_not_checked_is_not_all_exist(repo, run):
    add(repo, steps("acme/gone@v1", "acme/tool@v7"))
    assert run()[0] == 2


@POSIX
def test_a_slow_lookup_times_out(tmp_path, monkeypatch):
    slow = tmp_path / "git"
    slow.write_text("#!/bin/sh\nsleep 30 &\nwait\n", encoding="utf-8")
    slow.chmod(0o755)
    monkeypatch.setattr(check_actions, "GIT", str(slow))
    monkeypatch.setattr(check_actions, "TIMEOUT", 0.5)
    refs, reason = check_actions.remote_refs(str(tmp_path), "acme", "tool")
    assert refs is None and "timeout" in reason


def test_a_timeout_ends_the_lookup_on_every_os(tmp_path, monkeypatch):
    """Windows has no process group to signal: the tree is ended with taskkill."""
    monkeypatch.setattr(check_actions, "TIMEOUT", 0.2)
    real = subprocess.Popen
    sleeper = [sys.executable, "-c", "import time; time.sleep(30)"]
    started = []

    def slow(args, **kwargs):
        if "ls-remote" not in args:  # network_settings() starts git too
            return real(args, **kwargs)
        started.append(real(sleeper, **kwargs))
        return started[-1]

    monkeypatch.setattr(check_actions.subprocess, "Popen", slow)
    start = time.monotonic()
    refs, reason = check_actions.remote_refs(str(tmp_path), "acme", "tool")
    assert refs is None and "timeout" in reason
    assert started[0].poll() is not None and time.monotonic() - start < 15


def test_each_repo_is_asked_once(repo, run, monkeypatch):
    add(repo, steps("acme/tool@v7", "acme/tool/a@v7", "acme/tool@v9.0.0"))
    asked = []
    real = check_actions.remote_refs
    monkeypatch.setattr(
        check_actions, "remote_refs", lambda *a: asked.append(a) or real(*a)
    )
    assert run()[0] == 0 and len(asked) == 1


def test_the_number_of_repos_has_a_cap(repo, run, monkeypatch):
    monkeypatch.setattr(check_actions, "MAX_REPOS", 1)
    add(repo, steps("acme/tool@v7", "actions/checkout@v7"))
    code, out, _ = run()
    assert code == 2 and "more than 1 repositories" in out


def test_a_long_line_costs_no_time():
    for text in (" " * 500_000 + "x", "- " * 100_000, "{ " * 100_000):
        start = time.monotonic()
        list(check_actions.uses(text))
        assert time.monotonic() - start < 5


def test_which_files_are_read(repo, run):
    add(repo, steps("acme/tool@v7"), ".github/workflows/a.yaml")
    add(repo, steps("actions/checkout@v7"), "action.yml")
    add(repo, steps("github/codeql-action@v7"), "tools/x/action.yaml")
    add(repo, steps("acme/tool@v11"), ".github/workflows/sub/b.yml")
    add(repo, steps("acme/tool@v12"), "other.yml")
    (repo / ".github/workflows/untracked.yml").write_text(
        steps("acme/tool@v13"), encoding="utf-8"
    )
    code, out, _ = run(path=repo / "tools")  # a folder inside the repo is the repo
    assert code == 0 and out.count("✓") == 3, out


def test_a_tracked_link_is_not_followed(repo, run, tmp_path):
    outside = tmp_path / "outside.yml"
    outside.write_text(steps("acme/private-name@v1"), encoding="utf-8")
    link = repo / ".github/workflows/link.yml"
    link.parent.mkdir(parents=True)
    if not can_symlink(tmp_path):
        pytest.skip("this user may not make symlinks")
    link.symlink_to(outside)
    git(repo, "add", "-f", str(link))
    code, out, _ = run()
    assert code == 2 and "private-name" not in out and "a link" in out


def test_a_repo_without_workflows(repo, run):
    add(repo, "x\n", "a.txt")
    assert run()[:2] == (0, "  ✓ no actions from other repos to check\n")


@pytest.mark.parametrize("name", ["missing", "plain"])
def test_bad_input_gives_a_message(tmp_path, run, name):
    (tmp_path / "plain").mkdir()
    code, out, err = run(path=tmp_path / name)
    assert code == 2 and not out
    assert "no git checkout" in err and "Traceback" not in err


@pytest.mark.parametrize("args", [[], ["a", "b"], ["--help"]])
def test_usage(args, capsys):
    assert check_actions.main(args) == 2
    assert "usage:" in capsys.readouterr().err


def plant(repo, tmp_path, github):
    """A config and hooks in the checked repo that name a program, or move the lookup."""
    ran = tmp_path / "ran"
    program = tmp_path / "program"
    program.write_text(f"#!/bin/sh\ntouch '{ran}'\n", encoding="utf-8")
    program.chmod(0o755)
    for key in (
        "core.fsmonitor",
        "core.sshCommand",
        "core.askPass",
        "credential.helper",
        "hook.x.command",
    ):
        git(repo, "config", key, str(program))
    git(repo, "config", "hook.x.event", "post-index-change")
    git(repo, "config", f"url.{tmp_path}/elsewhere/.insteadOf", f"{github}/")
    for name in ("post-index-change", "reference-transaction"):
        (repo / ".git/hooks" / name).write_bytes(program.read_bytes())
        (repo / ".git/hooks" / name).chmod(0o755)
    return ran


@POSIX
def test_the_config_of_the_checked_repo_runs_and_moves_nothing(
    repo, run, tmp_path, github, monkeypatch
):
    add(repo, steps("acme/tool@v7"))
    ran = plant(repo, tmp_path, github)
    monkeypatch.chdir(repo)  # the lookup must not read the repo that we stand in
    code, out, _ = run()
    assert code == 0, out
    assert not ran.exists()
    # Control: plain git does run it, so the plant works
    subprocess.run(["git", "-C", str(repo), "status"], capture_output=True, check=False)
    assert ran.exists()


def test_the_lookup_takes_no_login_and_no_prompt(monkeypatch):
    monkeypatch.setenv("GIT_ASKPASS", "/x")
    monkeypatch.setenv("GIT_CONFIG_PARAMETERS", "'credential.helper=x'")
    env = check_actions.lookup_env("https://github.com")
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_CONFIG_GLOBAL"] == env["HOME"] == env["USERPROFILE"] == os.devnull
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert env["GIT_ALLOW_PROTOCOL"] == "https"
    assert "GIT_CONFIG_PARAMETERS" not in env and env["GIT_ASKPASS"] == ""


def test_the_lookup_keeps_only_the_proxy_settings_of_the_user(repo, monkeypatch):
    monkeypatch.setenv(
        "GIT_CONFIG_PARAMETERS",
        "'http.proxyAuthMethod'='basic' 'credential.helper'='x' 'url.x.insteadOf'='y'",
    )
    # The config of this Mac must not decide the result
    for name in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"):
        monkeypatch.setenv(name, os.devnull)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "0")
    git(repo, "config", "http.proxy", "http://from-the-repo")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("GIT_DIR", str(repo / ".git"))
    env = check_actions.lookup_env("https://github.com")
    keys = [env[f"GIT_CONFIG_KEY_{i}"] for i in range(int(env["GIT_CONFIG_COUNT"]))]
    assert keys == ["http.proxyauthmethod"]
    assert env["GIT_CONFIG_VALUE_0"] == "basic"


def test_the_launcher_of_the_plugin_runs_it(repo):
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("no bash")
    add(repo, steps(f"a/b@{SHA}"))
    result = subprocess.run(
        [bash, str(CLAUDE / "hooks/py.sh"), "../check_actions.py", str(repo)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env_for(),
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "pinned" in result.stdout


def test_each_place_of_a_missing_version_is_named(repo, run):
    for name in ("ci", "release"):
        add(repo, steps("acme/tool@v10"), f".github/workflows/{name}.yml")
    found = line(run()[1], "acme/tool@v10")
    assert "ci.yml:4" in found and "release.yml:4" in found


def test_a_certificate_file_in_the_home_folder_is_found(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_PARAMETERS", "'http.sslCAInfo'='~/certs/ca.pem'")
    settings = dict(check_actions.network_settings())
    # git writes forward slashes, also on Windows
    assert Path(settings["http.sslcainfo"]) == tmp_path / "certs/ca.pem"
