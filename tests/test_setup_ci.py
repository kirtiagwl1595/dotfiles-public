"""The local CI of every project: the template, `scaffold.py --ci` and `repo_setup.py ci` (D48)."""

import os
import re
import subprocess
import sys

import pytest
from hookrun import ROOT, git
from test_launcher import bash_exe
from test_setup_docs import commit, note, repo, script

CLAUDE = ROOT / "claude"
sys.path.insert(0, str(CLAUDE))
import setup_ci

__all__ = ["repo"]  # the fixture

ENGINE = (setup_ci.CI / "engine.sh").read_text(encoding="utf-8").strip()
CONFIG = ".pre-commit-config.yaml"
KINDS = ["python", "rust", "node", "other"]


def scaffold(*args):
    return subprocess.run(
        [sys.executable, "-B", str(CLAUDE / "scaffold.py"), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def files(root):
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def make_script(folder, checks, name=setup_ci.SCRIPT):
    """A ci-local.sh with the real engine and these quick checks."""
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = "".join(f"  '{c}'\n" for c in checks)
    # Bytes: on Windows, text mode writes CRLF
    path.write_bytes(f"#!/usr/bin/env bash\nCHECKS=(\n{lines})\n\n{ENGINE}\n".encode())
    return path


def run(path, cwd, **env):
    keep = {k: v for k, v in os.environ.items() if k not in ("CI", "PRE_COMMIT")}
    return subprocess.run(
        [bash_exe(), path.as_posix()],
        cwd=cwd,
        env={**keep, **env},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=60,
    )


# ── one engine everywhere ───────────────────────────────────────────────────
def test_this_repo_uses_the_engine_of_the_template():
    assert (
        setup_ci.engine((ROOT / setup_ci.SCRIPT).read_text(encoding="utf-8")) == ENGINE
    )


@pytest.mark.parametrize("kind", KINDS)
def test_every_kind_gets_the_same_engine_and_valid_bash(tmp_path, kind):
    text = setup_ci.script(kind, '{"scripts": {"test": "node --test"}}')
    assert setup_ci.engine(text) == ENGINE
    (tmp_path / "ci.sh").write_bytes(text.encode())
    assert not subprocess.run(
        [bash_exe(), "-n", (tmp_path / "ci.sh").as_posix()], check=False
    ).returncode


def test_the_tests_of_each_language_run_in_parallel():
    assert "pytest -n auto --dist worksteal" in setup_ci.script("python")
    rust = setup_ci.script("rust")
    assert "cargo nextest run" in rust and "cargo test --locked" in rust
    # 2 cargo commands on one target folder wait for each other
    assert "CARGO_TARGET_DIR=target/clippy cargo clippy" in rust


def test_node_checks_come_from_package_json():
    package = '{"scripts": {"test": "vitest", "typecheck": "tsc", "start": "node ."}}'
    assert setup_ci.npm_checks(package) == [
        "npm run --silent typecheck",
        "npm run --silent test",
    ]
    stub = '{"scripts": {"test": "echo \\"Error: no test specified\\" && exit 1"}}'  # npm init
    assert setup_ci.npm_checks(stub) == []
    assert setup_ci.npm_checks("no json") == setup_ci.npm_checks("[]") == []


# ── the engine ──────────────────────────────────────────────────────────────
def test_the_engine_reports_each_check(tmp_path):
    """No skip on Windows: there this runs in Git Bash."""
    green = run(make_script(tmp_path, ["true", "echo quiet"]), tmp_path)
    assert green.returncode == 0, green.stdout + green.stderr
    assert "all 2 checks passed" in green.stdout
    red = run(make_script(tmp_path, ["true", "echo why; exit 3"]), tmp_path)
    assert red.returncode == 1 and "why" in red.stdout.splitlines()
    assert "failed" in red.stderr and "checks passed" not in red.stdout


# It starts the engine, waits until its check runs, and stops it as a user or a CI server does
STOP = """bash "$1" >/dev/null 2>&1 & pid=$!
for i in $(seq 100); do [ -e beat ] && break; sleep 0.1; done
[ -e beat ] || { echo "the check did not start"; exit 9; }
kill -TERM $pid; wait $pid; echo "exit $?"
rm -f beat; sleep 1; [ ! -e beat ] || echo "the check still runs"
"""


def test_a_stopped_engine_leaves_no_check_behind(tmp_path):
    path = make_script(tmp_path, ["while :; do touch beat; sleep 0.1; done"])
    result = subprocess.run(
        [bash_exe(), "-c", STOP, "stop", path.as_posix()],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=60,
    )
    assert result.stdout.split("\n") == ["exit 143", ""], result.stdout + result.stderr


def test_line_ends_do_not_make_an_engine_older():
    text = setup_ci.script("rust")
    assert not setup_ci.script_faults("x", text.replace("\n", "\r\n"))


def test_an_empty_list_is_an_error_not_a_pass(tmp_path):
    result = run(make_script(tmp_path, []), tmp_path)
    assert result.returncode == 1 and "CHECKS" in result.stderr


def test_the_checks_do_not_get_the_git_variables_of_the_hook(tmp_path, repo):
    # Before: `git -C <tmp>` in a test changed the real repo when a hook of a worktree ran it
    path = make_script(tmp_path, ['test -z "${GIT_DIR+x}${GIT_INDEX_FILE+x}"'])
    result = run(path, tmp_path, GIT_DIR=str(repo / ".git"), GIT_INDEX_FILE="x")
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_checks_do_not_get_the_push_of_the_hook(tmp_path):
    # Before: a test that ran in the push hook compared its own repo with the commit of that push
    path = make_script(tmp_path, ["env | grep ^PRE_COMMIT"])
    push = {
        f"PRE_COMMIT_{name}": "x"
        for name in ("FROM_REF", "TO_REF", "SOURCE", "REMOTE_URL")
    }
    result = run(path, tmp_path, PRE_COMMIT="1", PRE_COMMIT_HOME="cache", **push)
    assert result.returncode == 0, result.stdout + result.stderr
    path = make_script(tmp_path, ["env | grep ^PRE_COMMIT | grep -v ^PRE_COMMIT_HOME="])
    assert (
        run(path, tmp_path, PRE_COMMIT="1", PRE_COMMIT_HOME="cache", **push).returncode
        == 1
    )


def test_uncommitted_changes_give_a_warning(repo):
    path = make_script(repo, ["true"])
    commit(repo, {"a.txt": "1\n"})
    clean = run(path, repo)
    assert clean.returncode == 0 and "warning" not in clean.stderr
    (repo / "a.txt").write_text("2\n", encoding="utf-8")
    changed = run(path, repo)
    assert changed.returncode == 0 and "a.txt" in changed.stderr
    # At a commit the staged file is what the commit gets; an untracked one is not in it
    git(repo, "add", "a.txt")
    assert "warning" not in run(path, repo, PRE_COMMIT="1").stderr
    (repo / "new.txt").write_text("x\n", encoding="utf-8")
    at_commit = run(path, repo, PRE_COMMIT="1").stderr
    assert "new.txt" in at_commit and "a.txt" not in at_commit


def test_a_push_of_another_commit_gives_a_warning(repo):
    path = make_script(repo, ["true"])
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "ci")
    head = git(repo, "rev-parse", "HEAD")
    same = run(path, repo, PRE_COMMIT="1", PRE_COMMIT_TO_REF=head)
    other = run(path, repo, PRE_COMMIT="1", PRE_COMMIT_TO_REF="1" * 40)
    assert "warning" not in same.stderr and "1" * 9 in other.stderr


def test_it_checks_the_worktree_that_you_are_in(tmp_path, repo):
    # The team form lives only in the main checkout, and Claude works in a worktree
    path = make_script(repo, ["pwd > where"], setup_ci.LOCAL_SCRIPT)
    commit(repo, {"a.txt": "1\n"})
    tree = tmp_path / "tree"
    git(repo, "worktree", "add", "-q", str(tree))
    assert run(path, tree).returncode == 0
    assert (tree / "where").exists() and not (repo / "where").exists()
    # Started from another project, it checks its own repo
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    assert run(path, elsewhere).returncode == 0
    assert (repo / "where").exists()


# ── scaffold.py ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("kind", ["python", "rust", "other"])
def test_a_new_project_gets_the_hook_and_the_script(tmp_path, kind):
    assert scaffold(kind, tmp_path).returncode == 0
    config = (tmp_path / CONFIG).read_text(encoding="utf-8")
    assert setup_ci.stages(config) == ["pre-push"]
    assert (tmp_path / setup_ci.SCRIPT).is_file()


@pytest.mark.parametrize("kind", ["python", "rust", "other"])
def test_an_existing_repo_gets_both_or_neither(tmp_path, kind):
    """A hook that names a missing script stops each push."""
    assert scaffold(kind, tmp_path, "--existing").returncode == 0
    assert not setup_ci.stages((tmp_path / CONFIG).read_text(encoding="utf-8"))
    assert setup_ci.SCRIPT not in files(tmp_path)
    (tmp_path / CONFIG).unlink()
    assert scaffold(kind, tmp_path, "--ci").returncode == 0
    assert setup_ci.stages((tmp_path / CONFIG).read_text(encoding="utf-8")) == [
        "pre-push"
    ]
    assert setup_ci.SCRIPT in files(tmp_path)


def test_a_kept_config_gets_the_lines_to_add(tmp_path):
    (tmp_path / CONFIG).write_text("repos: []\n", encoding="utf-8")
    result = scaffold("python", tmp_path, "--ci")
    assert (tmp_path / CONFIG).read_text(encoding="utf-8") == "repos: []\n"
    for line in ("default_stages", "default_install_hook_types", "id: ci-local"):
        assert line in result.stderr, line


def test_scripts_keep_lf_on_windows(tmp_path):
    assert scaffold("other", tmp_path, "--ci").returncode == 0
    assert setup_ci.keeps_lf((tmp_path / ".gitattributes").read_text(encoding="utf-8"))
    for name in (setup_ci.SCRIPT, ".gitattributes", CONFIG):
        assert b"\r" not in (tmp_path / name).read_bytes(), name


def test_kept_attributes_get_the_line_to_add(tmp_path):
    (tmp_path / ".gitattributes").write_text("*.png binary\n", encoding="utf-8")
    result = scaffold("rust", tmp_path, "--ci")
    assert setup_ci.LF_RULE in result.stderr
    kept = (tmp_path / ".gitattributes").read_text(encoding="utf-8")
    assert kept == "*.png binary\n"
    for text, good in [
        ("* text=auto eol=lf\n", True),
        ("# *.sh text eol=lf\n", False),
        ("*.sh eol=crlf\n", False),
    ]:
        assert setup_ci.keeps_lf(text) is good, text


PROJECT = '[dependency-groups]\ndev = ["ruff>=0.17", "pytest>=9", "pytest-xdist>=3"]\n'


@pytest.mark.parametrize(
    "project, locked, want",
    [
        (PROJECT, True, []),
        (PROJECT, False, ["uv.lock"]),
        # pytest-xdist alone must not count as pytest
        (PROJECT.replace('"pytest>=9", ', ""), True, ["pytest"]),
        ("", False, ["ruff", "pytest", "pytest-xdist", "uv.lock"]),
    ],
)
def test_what_the_python_checks_need_is_named(tmp_path, project, locked, want):
    """Else the first push stops for a reason that is not in the code."""
    (tmp_path / "pyproject.toml").write_text(project, encoding="utf-8")
    if locked:
        (tmp_path / "uv.lock").write_text("", encoding="utf-8")
    result = scaffold("python", tmp_path, "--ci")
    assert result.returncode == 0
    line = [x for x in result.stderr.splitlines() if "the Python checks need" in x]
    assert bool(line) == bool(want), result.stderr
    if want:
        assert f"need {', '.join(want)}, not found" in line[0]
        assert ("uv add --dev" in line[0]) == (want != ["uv.lock"])
        # In a team repo the packages are the team's: change your own list
        team = scaffold("python", tmp_path, "--ci", "--team").stderr
        assert "CHECKS" in team and "uv add" not in team


def test_no_hook_of_the_templates_runs_twice():
    # A hook with no stage also runs at a push: the serial tests would run before the parallel ones
    configs = list((CLAUDE / "templates").glob(f"*/{CONFIG}"))
    assert len(configs) == 3
    for path in configs:
        assert "default_stages: [pre-commit]\n" in path.read_text(encoding="utf-8"), (
            path
        )


def test_the_hook_needs_no_execute_bit():
    # scaffold.py writes plain files
    assert "entry: bash scripts/ci-local.sh" in setup_ci.hook()


def test_a_team_repo_gets_one_file_that_git_ignores(tmp_path):
    result = scaffold("rust", tmp_path, "--ci", "--team")
    assert result.returncode == 0 and files(tmp_path) == {setup_ci.LOCAL_SCRIPT}
    text = (tmp_path / setup_ci.LOCAL_SCRIPT).read_text(encoding="utf-8")
    assert setup_ci.SCRIPT not in text.split(setup_ci.MARK)[0]
    git(tmp_path, "init", "-q")
    ignore = f"core.excludesFile={(ROOT / 'git/gitignore_global').as_posix()}"
    git(tmp_path, "-c", ignore, "check-ignore", "-q", setup_ci.LOCAL_SCRIPT)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("server", list(setup_ci.SERVERS))
def test_the_server_job_calls_the_same_script(tmp_path, kind, server):
    result = scaffold(kind, tmp_path, "--ci", "--server", server)
    assert result.returncode == 0, result.stderr
    text = (tmp_path / setup_ci.SERVERS[server]).read_text(encoding="utf-8")
    assert f"bash {setup_ci.SCRIPT}" in text
    assert "<" not in text and "timeout" in text
    assert re.search(r"cancel-in-progress|interruptible", text)  # it stops old runs
    if kind != "other":
        assert "cache" in text and "Planned" not in text
    # A shared group: a third push to the default branch would cancel the run that waits
    assert "github.ref " not in text
    uses = re.findall(r"uses: (\S+)", text)
    assert all(re.search(r"@[0-9a-f]{40}$", u) for u in uses), uses
    # Only the job of this language
    images = re.findall(r"^  image:", text, re.MULTILINE)
    assert len(images) == (1 if server == "gitlab" else 0)


def test_the_server_job_runs_on_the_default_branch(tmp_path, repo):
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
    scaffold("python", repo, "--ci", "--server", "github")
    text = (repo / setup_ci.SERVERS["github"]).read_text(encoding="utf-8")
    assert "branches: [trunk]" in text


@pytest.mark.parametrize(
    "args",
    [
        ("node",),
        ("python", "--server", "github"),
        ("python", "--team"),
        ("python", "--ci", "--team", "--server", "gitlab"),
        ("python", "--ci", "--existing"),
    ],
)
def test_options_with_no_meaning_are_refused(tmp_path, args):
    result = scaffold(args[0], tmp_path, *args[1:])
    assert result.returncode == 2 and "Traceback" not in result.stderr
    assert not files(tmp_path)


def test_a_new_project_pushes_through_the_local_ci(tmp_path):
    """The whole way: scaffold, install, commit, push. A failing check stops the push."""
    pytest.importorskip("pre_commit")  # the test command of AGENTS.md brings it
    root, remote = tmp_path / "p", tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    root.mkdir()
    git(root, "init", "-q", "-b", "feature/x")
    # A CI runner has no Git identity
    git(root, "config", "user.name", "t")
    git(root, "config", "user.email", "t@example.com")
    git(root, "remote", "add", "origin", remote.as_posix())
    assert scaffold("other", root).returncode == 0
    # Only the local hook: the others would be downloaded, and the test needs no network
    head, _, _ = (root / CONFIG).read_text(encoding="utf-8").partition("repos:")
    (root / CONFIG).write_text(f"{head}repos:\n{setup_ci.hook()}", encoding="utf-8")

    def push(check):
        make_script(root, [check])
        git(root, "add", "-A")
        git(root, "commit", "-qm", "x", "--allow-empty")
        return subprocess.run(
            ["git", "-C", str(root), "push", "origin", "feature/x"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            env={**os.environ, "PRE_COMMIT_HOME": str(tmp_path / "cache")},
        )

    install = [sys.executable, "-m", "pre_commit", "install"]
    subprocess.run(install, cwd=root, check=True, capture_output=True)
    stopped = push("false")
    assert stopped.returncode != 0 and "ci-local" in stopped.stdout + stopped.stderr
    assert not git(remote, "branch", "--list")
    passed = push("true")
    out = passed.stdout + passed.stderr
    assert passed.returncode == 0, out
    assert "all 1 checks passed" in out  # verbose: the report shows also when it passes
    assert "warning" not in out
    assert "feature/x" in git(remote, "branch", "--list")


# ── repo_setup.py ci ────────────────────────────────────────────────────────
def ci(repo, *args):
    """{mark: {name: why}} as the command prints them."""
    result = script("repo_setup.py", "ci", repo, *args)
    assert result.returncode == 0, result.stderr
    found = {"!": {}, "~": {}}
    for line in result.stdout.splitlines()[1:]:
        if not line.startswith("  ✓"):
            mark, name, why = re.fullmatch(r"  ([!~]) ([^:]+): (.+)", line).groups()
            found[mark][name] = why
    return found


def add_ci(repo, kind="python"):
    commit(repo, {"pyproject.toml": "[project]\nname = 'x'\n"})
    assert scaffold(kind, repo, "--ci").returncode == 0
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "ci")


def install(repo, *stages):
    for stage in stages:
        hook = repo / ".git/hooks" / stage
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\n# generated by pre-commit\n", encoding="utf-8")


def at_the_remote(repo):
    """origin/main has what main has: the check reads the branch that a PR targets."""
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")


def test_a_repo_with_no_code_needs_no_ci(repo):
    commit(repo, {"notes.md": "x\n"})
    assert ci(repo) == {"!": {}, "~": {}}


def test_a_missing_ci_is_named(repo):
    commit(repo, {"pyproject.toml": "[project]\n"})
    assert ci(repo)["!"] == {setup_ci.SCRIPT: "missing"}
    # An offer: it does not come back in the line of each bulk run, also after a "no"
    assert "CI" not in note(repo)


def test_a_complete_ci_is_in_order(repo):
    add_ci(repo)
    git(repo, "remote", "add", "origin", "https://github.com/me/x.git")
    at_the_remote(repo)
    assert "not installed" in ci(repo)["!"]["pre-push hook"]
    install(repo, "pre-push")
    assert ci(repo) == {"!": {}, "~": {}}


def test_each_fault_is_found():
    good = setup_ci.script("python")
    config = (CLAUDE / "templates/other-project" / CONFIG).read_text(
        encoding="utf-8"
    ) + setup_ci.hook()

    def faults(text=good, hook=config, remote=True, installed=True, lf="*.sh eol=lf"):
        have = {
            setup_ci.SCRIPT: text,
            CONFIG: hook,
            "pyproject.toml": "",
            ".gitattributes": lf,
        }
        found = setup_ci.check(have, have.get, lambda stage: installed, remote)
        return [(f.name, f.hard) for f in found]

    assert faults() == []
    assert faults(text=good + "x\n") == [(setup_ci.SCRIPT, True)]
    assert faults(text=good.replace(" -n auto", "")) == [(setup_ci.SCRIPT, False)]
    assert faults(text=setup_ci.script("other")) == [(setup_ci.SCRIPT, True)]
    assert faults(hook="repos: []\n") == [(CONFIG, False)]
    assert faults(lf="") == [(".gitattributes", False)]
    # With no remote a push never comes. Only a hint: a new project can get its remote later
    assert faults(remote=False) == [(CONFIG, False)]
    at_commit = config.replace("stages: [pre-push]", "stages: [pre-commit]")
    assert faults(hook=at_commit, remote=False) == []
    assert faults(installed=False) == [("pre-push hook", True)]
    # Another script of the same name is the owner's: hints only
    assert {hard for _, hard in faults(text="make ci\n", hook="repos: []\n")} == {False}


def test_a_commented_check_is_not_a_check():
    text = setup_ci.script("other").replace("CHECKS=(\n", 'CHECKS=(\n  # "npm test"\n')
    assert setup_ci.list_of(text) == []


# ── the skills ──────────────────────────────────────────────────────────────
def test_setup_repo_asks_a_team_repo_where_its_ci_runs():
    skill = (CLAUDE / "skills/setup-repo/SKILL.md").read_text(encoding="utf-8")
    assert "`PY ci " in skill
    step = skill.split("**7a. CI.**")[1].split("\n8. ")[0]
    for word in ("GitLab CI", "GitHub Actions", "local only", "--team", "--shared"):
        assert word in step, word
    assert "--allow-missing-config" in step
    assert "3 times" in step  # parallel tests can hide a race


def test_new_projects_get_the_parallel_test_runner():
    skill = (CLAUDE / "skills/new-project/SKILL.md").read_text(encoding="utf-8")
    zshrc = (ROOT / "shell/zsh/.zshrc").read_text(encoding="utf-8")
    assert "pytest-xdist" in skill and "pytest-xdist" in zshrc
