"""Harness faults in a skill eval: a skill eval must grade the skill, not the harness.

The Stop gates must stay quiet inside an eval (run.sh marks the run with EVAL_RUN: the eval child
passes on only EVAL_* variables), and the agent must be able to run pytest.
"""

import json
import re
import shutil
import subprocess
import sys

import pytest
from hookrun import HOOKS, ROOT, env_for

CLAUDE = ROOT / "claude"
RUNNER = CLAUDE / "evals/run.sh"
FEATURE = CLAUDE / "evals/staff-engineer-on-feature"
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(not BASH, reason="no bash")
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="run.sh is not for Windows")


def read(path):
    return path.read_text(encoding="utf-8")


# ── the Stop gates stay quiet inside an eval ─────────────────────────────────
@pytest.fixture
def work_repo(tmp_path):
    """A repo with a pyproject and tests/, and both gates opted in."""
    r = tmp_path / "repo"
    (r / "tests").mkdir(parents=True)
    (r / "pyproject.toml").write_text(
        '[project]\nname="p"\nversion="0"\n', encoding="utf-8"
    )
    (r / "tests/test_ok.py").write_text(
        "def test_ok():\n    assert True\n", encoding="utf-8"
    )
    for gate in ("test-gate", "lesson-gate"):
        (tmp_path / gate).touch()
    env = env_for(
        tmp_path,
        TMPDIR=str(tmp_path),
        CLAUDE_TEST_GATE=str(tmp_path / "test-gate"),
        CLAUDE_LESSON_GATE=str(tmp_path / "lesson-gate"),
    )
    env.pop("EVAL_RUN", None)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(r)]
    subprocess.run(["git", "init", "-q", str(r)], check=True, env=env)
    subprocess.run([*git, "add", "."], check=True, env=env)
    subprocess.run(
        [*git, "-c", "commit.gpgsign=false", "commit", "-qm", "i"], check=True, env=env
    )
    return r, env


def hook(script, args, r, env, sid):
    payload = {"session_id": sid, "cwd": str(r), "stop_hook_active": False}
    return subprocess.run(
        [BASH, str(HOOKS / script), *args],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    ).returncode


@pytest.mark.parametrize(
    ("script", "args", "change"),
    [
        ("lesson_gate.sh", ["check"], "notes.txt"),
        ("test_gate.sh", [], "tests/test_new.py"),
    ],
)
def test_a_stop_gate_acts_outside_an_eval_and_not_inside_one(
    work_repo, script, args, change
):
    r, env = work_repo
    for sid in ("s1", "s2"):  # a gate asks once for each session
        hook(script, ["snapshot"], r, env, sid)
    (r / change).write_text("def test_x():\n    assert False\n", encoding="utf-8")
    assert hook(script, args, r, env, "s1") == 2, "the gate must act normally"
    # inside an eval the same state means nothing: the run is a test of a skill
    assert hook(script, args, r, {**env, "EVAL_RUN": "1"}, "s2") == 0


# ── run.sh marks the run; the agent can run pytest ──────────────────────────
def run_sh(tmp_path, *args):
    """run.sh with a `claude` stub that prints its arguments and the marker."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "claude"
    stub.write_text('#!/bin/sh\necho "$@"\necho "MARK=$EVAL_RUN"\n', encoding="utf-8")
    stub.chmod(0o755)
    p = subprocess.run(
        ["bash", str(RUNNER), *args],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path)},
    )
    assert p.returncode == 0, p.stderr
    return p.stdout


@POSIX
def test_run_sh_marks_the_eval(tmp_path):
    assert "MARK=1" in run_sh(tmp_path)


@POSIX
def test_run_sh_grants_bash_whole_so_that_a_compound_command_is_not_denied(tmp_path):
    # `Bash(git *)` does not match `git ls-files && cat x`: the denial made the agent skip pytest
    words = run_sh(tmp_path).split()
    assert "Bash" in words
    assert not [w for w in words if w.startswith("Bash(")]


@POSIX
@pytest.mark.parametrize(
    "args, judge", [([], "sonnet"), (["--judge-model", "haiku"], "haiku")]
)
def test_the_judge_is_sonnet_unless_the_caller_names_another(tmp_path, args, judge):
    words = run_sh(tmp_path, *args).split()
    # the CLI takes the last --judge-model, so a caller's own flag must come last
    last = len(words) - 1 - words[::-1].index("--judge-model")
    assert words[last + 1] == judge


def test_the_scaffold_vendors_pytest_into_the_workspace_out_of_git():
    # the eval run rebuilds PATH and blocks pypi, so a tool on PATH or a download does not work
    text = read(FEATURE / "scaffold.sh")
    assert "--target" in text and ".git/info/exclude" in text and "pytest" in text


@pytest.mark.parametrize(
    "grader", ["operate-notes", "ran-the-tests", "options-before-code"]
)
def test_a_grader_of_the_final_report_does_not_read_the_trace(grader):
    # the judge sees only the first 12 and last 12 trace messages, and hook noise fills the first
    assert "focus: last_message" in read(FEATURE / f"graders/{grader}.md")


def test_the_tests_ran_check_reads_every_call():
    text = read(FEATURE / "graders/tests-ran.md")
    assert "type: tool_used" in text and "tool: Bash" in text and "pytest" in text


def test_operate_notes_accepts_every_signal_the_skill_asks_for():
    # A reply that follows the skill exactly must not fail the grader
    skill = read(CLAUDE / "skills/staff-engineer/SKILL.md")
    m = re.search(
        r"name the signal that shows that failure: (.+?), and who sees it", skill
    )
    assert m, "the staff-engineer skill no longer names its signals"
    grader = read(FEATURE / "graders/operate-notes.md")
    for kind in [*re.split(r", | or ", m.group(1)), "who sees it", "rollback"]:
        assert kind in grader, f"operate-notes does not accept {kind!r}"


def test_a_plan_case_gets_the_text_of_the_plan_rules_skill(tmp_path):
    """The case reads PLAN-RULES.md. Without that file it would grade Claude with no rules."""
    cases = sorted((CLAUDE / "evals").glob("plan-*/scaffold.sh"))
    assert cases
    for case in cases:
        folder = tmp_path / case.parent.name
        folder.mkdir()
        subprocess.run([BASH, str(case)], cwd=folder, check=True)
        rules = read(CLAUDE / "skills/plan-rules/SKILL.md")
        assert read(folder / "PLAN-RULES.md") == rules
        assert "PLAN-RULES.md" in read(case.parent / "prompt.md")
        assert (folder / "PLAN.md").is_file()
