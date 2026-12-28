"""log_prompts.py counts the permission dialogs that a guard ask caused. It never decides."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from hookrun import HOOKS, env_for
from test_launcher import bash_exe, stub_dir

SENTINEL = "zq9sentinel"
HOOKS_JSON = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))


def prompt_command():
    (group,) = HOOKS_JSON["hooks"]["PermissionRequest"]
    assert group["matcher"] == "Bash|PowerShell"
    (hook,) = group["hooks"]
    return hook["command"]


def request(tmp_path, text, root=HOOKS.parent, path=None):
    """Run the hook as Claude Code does, with `text` on stdin."""
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    env = env_for(
        tmp_path,
        CLAUDE_PLUGIN_ROOT=root.as_posix(),
        CLAUDE_PLUGIN_DATA=str(data),
        EVAL_RUN="",
    )
    if path:
        env["PATH"] = str(path)
    p = subprocess.run(
        [bash_exe(), "-c", prompt_command()],
        input=text.encode("utf-8"),
        capture_output=True,
        check=False,
        env=env,
    )
    log = data / "deny-log.tsv"
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return p.returncode, p.stdout.decode(), p.stderr.decode("utf-8", "replace"), lines


def payload(cmd, tool="Bash"):
    return json.dumps(
        {
            "hook_event_name": "PermissionRequest",
            "tool_name": tool,
            "tool_input": {"command": cmd},
            "cwd": os.getcwd(),
            "session_id": "s-1",
        },
        ensure_ascii=False,
    )


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
def test_a_dialog_that_a_guard_caused_gets_one_line(tmp_path, tool):
    cmd = f"git branch -D {SENTINEL}-é"
    code, out, err, lines = request(tmp_path, payload(cmd, tool))
    assert (code, out, err) == (0, "", "")
    (line,) = lines
    assert re.search(r"\tlog_prompts\tguard_compound\tprompt\ts-1\t", line)
    assert line.endswith("\tforced_branch_delete") and SENTINEL not in line


@pytest.mark.parametrize("cmd", ["ls", "pip install x"])
def test_no_line_when_no_guard_asked(tmp_path, cmd):
    # `pip install` is a block: the guard stops it before any dialog
    code, out, _, lines = request(tmp_path, payload(cmd))
    assert (code, out, lines) == (0, "", [])


@pytest.mark.parametrize("text", ["", "[]", "{", '{"tool_input": 3}'])
def test_bad_input_never_decides(tmp_path, text):
    code, out, err, lines = request(tmp_path, text)
    assert (code, out, lines) == (0, "", [])
    assert "log_prompts:" in err and "Traceback" not in err


@pytest.mark.parametrize("gone", ["guard_compound.py", "log_prompts.py", "py.sh"])
def test_a_missing_file_never_decides(tmp_path, gone):
    # Exit 2 would deny the request, and guard_bash.py exits 2 when a guard cannot load
    root = tmp_path / "claude"
    shutil.copytree(HOOKS, root / "hooks")
    (root / "hooks" / gone).unlink()
    code, out, err, lines = request(tmp_path, payload("git branch -D x"), root)
    assert (code, out, lines) == (0, "", [])
    if gone == "guard_compound.py":
        # One line with the session and the cause, and not "Blocked": nothing is blocked
        (line,) = err.splitlines()
        assert line.startswith("log_prompts:") and "s-1" in line
        assert "guard_compound" in line


def stubs_with_bash(tmp_path, python=None):
    """A PATH with bash, which the hook command names, and the Python stub or none."""
    programs = {"bash": f'exec "{Path(bash_exe()).as_posix()}" "$@"'}
    if python:
        programs["python3"] = f'exec "{Path(python).as_posix()}" "$@"'
    return stub_dir(tmp_path, **programs)


def test_a_missing_python_never_decides(tmp_path):
    code, out, err, lines = request(
        tmp_path, payload("ls"), path=stubs_with_bash(tmp_path)
    )
    assert (code, out, err, lines) == (0, "", "", [])


def test_a_real_python_on_a_short_path_counts(tmp_path):
    path = stubs_with_bash(tmp_path, sys.executable)
    lines = request(tmp_path, payload("git branch -D x"), path=path)[3]
    assert len(lines) == 1
