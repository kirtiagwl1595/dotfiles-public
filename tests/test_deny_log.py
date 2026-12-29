"""The guard deny log and its report.

A line holds the date, the hook, the guard, the kind, the session id and the check name:
never a path, a command or the reason text. Lines with no check name still count.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from hookrun import HOOKS, env_for
from test_launcher import bash_exe

LINE = re.compile(
    r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\t([a-z_]+)\t(guard_[a-z_]+)\t(block|deny|ask|prompt)\t([A-Za-z0-9-]{1,64}|-)"
    r"\t([a-z_]{1,40}|-)"
)
SENTINEL = "zq9sentinel"


def hook_env(data_dir, **extra):
    settings = {"CLAUDE_PLUGIN_DATA": str(data_dir), "EVAL_RUN": "", **extra}
    return env_for(**settings)


def guard(hook, payload, data_dir, **env):
    return subprocess.run(
        [sys.executable, "-B", str(HOOKS / hook)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=hook_env(data_dir, **env),
        check=False,
    )


def secret_read(session="s-1"):
    return {
        "tool_name": "Read",
        "tool_input": {"file_path": f"/home/me/.ssh/id_{SENTINEL}"},
        "cwd": str(Path.cwd()),
        "session_id": session,
    }


def shell(command, session="s-1", tool="Bash"):
    return {
        "tool_name": tool,
        "tool_input": {"command": command},
        "cwd": str(Path.cwd()),
        "session_id": session,
    }


def log_lines(data_dir):
    log = data_dir / "deny-log.tsv"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def test_a_block_writes_one_line_with_no_path(tmp_path):
    p = guard("guard_secrets.py", secret_read(), tmp_path)
    assert p.returncode == 2
    lines = log_lines(tmp_path)
    assert len(lines) == 1
    m = LINE.fullmatch(lines[0])
    assert m, lines[0]
    assert m.groups()[:4] == ("guard_secrets", "guard_secrets", "block", "s-1")


def test_the_bash_hook_names_the_guard_that_fired_and_no_command(tmp_path):
    guard("guard_bash.py", shell(f"pip install {SENTINEL}"), tmp_path)
    (line,) = log_lines(tmp_path)
    assert LINE.fullmatch(line).groups()[:2] == ("guard_bash", "guard_pip")
    assert SENTINEL not in line


def test_no_opinion_writes_nothing(tmp_path):
    guard("guard_pip.py", shell("ls"), tmp_path)
    assert log_lines(tmp_path) == []


def test_an_odd_session_id_is_not_logged(tmp_path):
    guard("guard_secrets.py", secret_read(session=f"/x/{SENTINEL} a"), tmp_path)
    (line,) = log_lines(tmp_path)
    assert LINE.fullmatch(line).group(4) == "-"
    assert SENTINEL not in line


@pytest.mark.parametrize("env", [{"EVAL_RUN": "1"}, {"CLAUDE_PLUGIN_DATA": ""}])
def test_no_data_folder_or_an_eval_run_writes_nothing(tmp_path, env):
    assert guard("guard_secrets.py", secret_read(), tmp_path, **env).returncode == 2
    assert not list(tmp_path.iterdir())


def test_a_log_that_cannot_be_written_keeps_the_decision(tmp_path):
    (tmp_path / "deny-log.tsv").mkdir()  # a folder where the file should be
    p = guard("guard_secrets.py", secret_read(), tmp_path)
    assert p.returncode == 2
    assert "private file" in p.stderr


# ── check names ─────────────────────────────────────────────────────────────
def demo_guard(tmp_path, *results):
    """A guard script whose checks return the given tuples, run like a real one."""
    script = tmp_path / "guard_demo.py"
    checks = ", ".join(f"lambda data, r={r!r}: r" for r in results)
    script.write_text(
        f"from _common import run_guard\n\nrun_guard({checks})\n", encoding="utf-8"
    )
    return guard(script, {"session_id": "s-1"}, tmp_path, PYTHONPATH=str(HOOKS))


def logged_check(tmp_path):
    (line,) = log_lines(tmp_path)
    m = LINE.fullmatch(line)
    assert m, line
    return m.group(5)


@pytest.mark.parametrize(
    ("result", "field"),
    [
        (("ask", "why"), "-"),
        (("ask", "why", "asked_part"), "asked_part"),
        (("ask", "why", "a" * 40), "a" * 40),
        (("ask", "why", "a" * 41), "-"),
        (("ask", "why", "two words"), "-"),
        (("ask", "why", f"x/{SENTINEL}"), "-"),
        (("ask", "why", "Upper"), "-"),
        (("ask", "why", ""), "-"),
        (("ask", "why", 7), "-"),
        (("ask", "why", None), "-"),
    ],
)
def test_the_sixth_field_is_the_check_name_or_a_dash(tmp_path, result, field):
    p = demo_guard(tmp_path, result)
    assert p.returncode == 0, p.stderr
    assert logged_check(tmp_path) == field


def test_the_check_name_never_reaches_the_hook_output(tmp_path):
    p = demo_guard(tmp_path, ("ask", "why", "asked_part"))
    assert json.loads(p.stdout) == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": "why",
        }
    }
    assert p.stderr == ""


def test_a_named_block_prints_only_the_message(tmp_path):
    p = demo_guard(tmp_path, ("block", "no", "asked_part"))
    assert (p.returncode, p.stdout, p.stderr) == (2, "", "no\n")


def test_the_log_names_the_check_of_the_strongest_result(tmp_path):
    demo_guard(tmp_path, ("ask", "a", "weak_one"), ("deny", "d", "strong_one"))
    assert logged_check(tmp_path) == "strong_one"


@pytest.mark.parametrize(
    ("tool", "tool_input", "name"),
    [
        (
            "Bash",
            {"command": f"security find-generic-password -s {SENTINEL} -w"},
            "secret_command",
        ),
        ("Bash", {"command": f"cat {SENTINEL}/.env"}, "env_name"),
        ("Bash", {"command": f"cat /x/.ssh/id_{SENTINEL}"}, "private_path"),
        ("PowerShell", {"command": f"type C:\\{SENTINEL}\\.env"}, "env_name"),
        ("Bash", {"command": f"echo {SENTINEL}" + "{a,b}" * 9}, "brace_limit"),
        # An SSH config may be read but not written
        ("Bash", {"command": f"echo {SENTINEL} > /x/.ssh/config"}, "write_target"),
        ("Bash", {"cmd": SENTINEL}, "no_command"),
        ("Read", {"file_path": f"/x/.ssh/id_{SENTINEL}"}, "private_path"),
        ("Read", {"file_path": f"/x/{SENTINEL}/.env"}, "env_name"),
        ("Write", {"file_path": "/x/.ssh/config"}, "private_path"),
        ("Glob", {"pattern": "**/.env*", "path": f"/x/{SENTINEL}"}, "glob_pattern"),
        ("Grep", {"pattern": SENTINEL, "glob": "*.env"}, "glob_pattern"),
    ],
)
def test_each_secret_block_logs_its_check_and_no_input(
    tmp_path, tool, tool_input, name
):
    payload = {"tool_name": tool, "tool_input": tool_input, "cwd": str(Path.cwd())}
    hook = "guard_bash.py" if tool in ("Bash", "PowerShell") else "guard_secrets.py"
    p = guard(hook, payload, tmp_path)
    assert p.returncode == 2, p.stderr
    assert logged_check(tmp_path) == name
    assert SENTINEL not in (tmp_path / "deny-log.tsv").read_text(encoding="utf-8")


def test_only_a_shell_block_says_how_to_write_the_name_as_text(tmp_path):
    hint = "Write tool"
    p = guard("guard_secrets.py", shell("cat ~/.ssh/id_rsa"), tmp_path)
    assert p.returncode == 2 and hint in p.stderr
    p = guard("guard_secrets.py", secret_read(), tmp_path)
    assert p.returncode == 2 and hint not in p.stderr


# ── report ──────────────────────────────────────────────────────────────────
def report(log, *args, now="2026-12-20T12:00:00Z"):
    return subprocess.run(
        [sys.executable, "-B", str(HOOKS / "_deny_log.py"), "report"]
        + ["--log", str(log), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env_for(DENY_LOG_NOW=now),
        check=False,
    )


def write_log(folder, rows):
    log = folder / "deny-log.tsv"
    log.write_text("".join("\t".join(r) + "\n" for r in rows), encoding="utf-8")
    return log


def test_report_headline_counts_secret_denies_and_repeat_tries_in_30_days(tmp_path):
    s, pip = "guard_secrets", "guard_pip"
    log = write_log(
        tmp_path,
        [
            # too old: more than 30 days before "now"
            ("2026-11-01T10:00:00Z", "guard_secrets", s, "block", "a"),
            ("2026-12-19T10:00:00Z", "guard_secrets", s, "block", "a"),
            # same session and guard within 10 minutes: a repeat try
            ("2026-12-19T10:05:00Z", "guard_bash", s, "block", "a"),
            # same guard, other session: not a repeat
            ("2026-12-19T10:06:00Z", "guard_secrets", s, "block", "b"),
            # same session, later than 10 minutes: not a repeat
            ("2026-12-19T11:00:00Z", "guard_secrets", s, "block", "a"),
            # another guard's repeat counts in the list, not in the headline
            ("2026-12-19T11:01:00Z", "guard_bash", pip, "deny", "a"),
            ("2026-12-19T11:02:00Z", "guard_bash", pip, "deny", "a"),
            # an ask is not a deny
            ("2026-12-19T11:03:00Z", "guard_bash", "guard_main_branch", "ask", "a"),
        ],
    )
    p = report(log)
    assert p.returncode == 0, p.stderr
    lines = p.stdout.splitlines()
    assert lines[0] == "secret guard denies (30 days): 4, repeat tries: 1"
    assert lines[1] == "all guards (30 days): 6 denies, 2 repeat tries"
    assert "  guard_secrets: 4" in lines and "  guard_pip: 2" in lines


def test_report_with_no_log_says_zero(tmp_path):
    p = report(tmp_path / "missing.tsv")
    assert p.returncode == 0
    assert (
        p.stdout.splitlines()[0] == "secret guard denies (30 days): 0, repeat tries: 0"
    )


def test_report_skips_a_bad_line_and_says_so(tmp_path):
    log = tmp_path / "deny-log.tsv"
    # CRLF and bytes that are not UTF-8 must not stop the report
    log.write_bytes(
        b"not a line \xff\r\n2026-12-19T10:00:00Z\tguard_bash\tguard_secrets\tblock\ta\r\n"
    )
    p = report(log)
    assert (
        p.stdout.splitlines()[0] == "secret guard denies (30 days): 1, repeat tries: 0"
    )
    assert "1 unreadable line skipped" in p.stdout


def test_report_bad_args_give_a_message_not_a_traceback(tmp_path):
    p = report(tmp_path / "x", "--days", "many")
    assert p.returncode == 2
    assert "Traceback" not in p.stderr


def test_report_counts_asks_per_check(tmp_path):
    compound, main = "guard_compound", "guard_main_branch"
    bash, day = "guard_bash", "2026-12-19T10:00:00Z"
    log = write_log(
        tmp_path,
        [
            (day, bash, "guard_secrets", "block", "a"),
            (day, bash, "guard_secrets", "block", "a", "env_name"),
            (day, bash, main, "ask", "a"),
            (day, bash, compound, "ask", "a", "asked_part"),
            (day, bash, compound, "ask", "a", "asked_part"),
            (day, bash, compound, "ask", "b", "asked_part"),
            (day, bash, compound, "ask", "b", "other_part"),
            (day, bash, compound, "ask", "b", "other_part"),
            # too old for 30 days
            ("2026-11-01T10:00:00Z", bash, compound, "ask", "a", "asked_part"),
        ],
    )
    p = report(log)
    assert p.returncode == 0, p.stderr
    assert p.stdout.splitlines() == [
        "secret guard denies (30 days): 2, repeat tries: 1",
        "all guards (30 days): 2 denies, 1 repeat tries",
        "  guard_secrets: 2",
        "asks (30 days): 6",
        "  guard_compound asked_part: 3",
        "  guard_compound other_part: 2",
        "  guard_main_branch -: 1",
        "prompts that a guard caused (30 days): 0",
    ]


@pytest.mark.parametrize(("args", "days"), [((), 30), (("--days", "7"), 7)])
def test_report_with_no_asks_says_zero(tmp_path, args, days):
    p = report(tmp_path / "missing.tsv", *args)
    assert p.stdout.splitlines()[-2:] == [
        f"asks ({days} days): 0",
        f"prompts that a guard caused ({days} days): 0",
    ]


# ── weekly report at session start ──────────────────────────────────────────
def session_start(data_dir, now, **env):
    """Run the SessionStart command of hooks.json that names the log, as Claude Code does."""
    if not shutil.which("bash"):
        pytest.skip("no bash")
    hooks = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    commands = [h["command"] for g in hooks["SessionStart"] for h in g["hooks"]]
    (command,) = [c for c in commands if "_deny_log.py" in c]
    root = HOOKS.parent.as_posix()
    p = subprocess.run(
        [bash_exe(), "-c", command],
        input=json.dumps({"hook_event_name": "SessionStart", "source": "startup"}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=hook_env(data_dir, CLAUDE_PLUGIN_ROOT=root, DENY_LOG_NOW=now, **env),
        check=False,
    )
    assert p.returncode == 0, p.stderr
    # Plain stdout would go into Claude's context; systemMessage goes to the user
    return json.loads(p.stdout)["systemMessage"] if p.stdout else None


def test_the_weekly_report_shows_once_in_7_days(tmp_path):
    ask = ("guard_bash", "guard_compound", "ask", "s-1", "asked_part")
    write_log(
        tmp_path,
        [("2026-12-10T12:00:00Z", *ask), ("2026-12-19T12:00:00Z", *ask)],
    )
    first = session_start(tmp_path, "2026-12-20T12:00:00Z")
    assert "asks (7 days): 1" in first
    assert "guard_compound asked_part: 1" in first
    assert session_start(tmp_path, "2026-12-20T12:01:00Z") is None
    assert session_start(tmp_path, "2026-12-27T11:59:59Z") is None
    assert "asks (7 days): 0" in session_start(tmp_path, "2026-12-27T12:00:00Z")


@pytest.mark.parametrize("env", [{"EVAL_RUN": "1"}, {"CLAUDE_PLUGIN_DATA": ""}])
def test_no_weekly_report_in_an_eval_run_or_with_no_data_folder(tmp_path, env):
    assert session_start(tmp_path, "2026-12-20T12:00:00Z", **env) is None
    assert not list(tmp_path.iterdir())


def test_a_damaged_stamp_shows_the_report_again(tmp_path):
    (tmp_path / "deny-report-last").write_text("not a date", encoding="utf-8")
    assert "asks (7 days): 0" in session_start(tmp_path, "2026-12-20T12:00:00Z")
    assert session_start(tmp_path, "2026-12-21T12:00:00Z") is None


def test_a_weekly_report_that_fails_says_so(tmp_path):
    (tmp_path / "deny-report-last").mkdir()
    assert "report failed" in session_start(tmp_path, "2026-12-20T12:00:00Z")


def test_the_report_finds_the_log_of_this_plugin_without_the_variable(tmp_path):
    """The user runs `report` from a terminal, where CLAUDE_PLUGIN_DATA is not set."""
    manifests = HOOKS.parent / ".claude-plugin"
    plugin, market = (
        json.loads((manifests / name).read_text(encoding="utf-8"))["name"]
        for name in ("plugin.json", "marketplace.json")
    )
    data = tmp_path / ".claude" / "plugins" / "data" / f"{plugin}-{market}"
    data.mkdir(parents=True)
    row = ("2026-12-19T10:00:00Z", "guard_bash", "guard_secrets", "block", "a")
    write_log(data, [row])
    env = env_for(tmp_path, DENY_LOG_NOW="2026-12-20T12:00:00Z", CLAUDE_PLUGIN_DATA="")
    p = subprocess.run(
        [sys.executable, "-B", str(HOOKS / "_deny_log.py"), "report"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    assert "all guards (30 days): 1 denies" in p.stdout


def test_parallel_hooks_write_whole_lines(tmp_path):
    """Claude Code runs the hooks of parallel tool calls at the same time."""
    script = tmp_path / "guard_bash.py"
    script.write_text(
        "import sys\n"
        f"sys.path.insert(0, {str(HOOKS)!r})\n"
        "import _deny_log\n"
        "for _ in range(100):\n"
        "    _deny_log.write('deny', 'guard_pip', {'session_id': sys.argv[1]}, 'x' * 30)\n",
        encoding="utf-8",
    )
    procs = [
        subprocess.Popen(
            [sys.executable, "-B", str(script), f"s-{i}" * (i + 1)],
            env=hook_env(tmp_path),
        )
        for i in range(6)
    ]
    assert [p.wait(timeout=60) for p in procs] == [0] * 6
    lines = log_lines(tmp_path)
    assert len(lines) == 600
    assert not [x for x in lines if not LINE.fullmatch(x)]


# ── prompts: the dialogs that a guard caused ────────────────────────────────
def test_a_prompt_line_names_a_hook_that_is_no_guard(tmp_path):
    script = tmp_path / "count_me.py"
    script.write_text(
        "import _deny_log\n"
        "_deny_log.write('prompt', 'guard_compound', {'session_id': 's-1'}, 'asked_part')\n",
        encoding="utf-8",
    )
    p = guard(script, {}, tmp_path, PYTHONPATH=str(HOOKS))
    assert p.returncode == 0, p.stderr
    (line,) = log_lines(tmp_path)
    assert LINE.fullmatch(line).groups() == (
        "count_me",
        "guard_compound",
        "prompt",
        "s-1",
        "asked_part",
    )


def test_the_report_counts_prompts_apart_from_asks_and_denies(tmp_path):
    log = tmp_path / "deny-log.tsv"
    row = "2026-12-20T10:00:0{}Z\t{}\tguard_compound\t{}\ts-1\tasked_part\n"
    log.write_text(
        row.format(0, "guard_bash", "ask")
        + row.format(1, "guard_bash", "ask")
        + row.format(2, "log_prompts", "prompt"),
        encoding="utf-8",
    )
    p = subprocess.run(
        [
            sys.executable,
            "-B",
            str(HOOKS / "_deny_log.py"),
            "report",
            "--log",
            str(log),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=hook_env(tmp_path, DENY_LOG_NOW="2026-12-21T00:00:00Z"),
        check=False,
    )
    assert p.returncode == 0, p.stderr
    out = p.stdout.splitlines()
    assert "all guards (30 days): 0 denies, 0 repeat tries" in out
    asks = out.index("asks (30 days): 2")
    prompts = out.index("prompts that a guard caused (30 days): 1")
    assert out[asks + 1] == "  guard_compound asked_part: 2"
    assert out[prompts + 1] == "  guard_compound asked_part: 1"
