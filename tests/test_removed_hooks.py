"""A removed hook stays as an empty script for a while: a session that was open at the update
still calls it, and a missing hook file exits 2, which blocks the tool call."""

import json
import subprocess

import pytest
from hookrun import HOOKS, bash, decision, env_for
from test_launcher import PY_SH, bash_exe

REMOVED = (
    "guard_loop.py",
    "loop_hook.py",
    "graphify_hint.sh",
    "churn_watch.py",
    "coach_prompt.py",
    "guard_egm.py",
)


@pytest.mark.parametrize("name", REMOVED)
def test_a_removed_hook_allows_everything(name):
    p = subprocess.run(
        [bash_exe(), str(PY_SH), name],
        input=json.dumps(bash("ls")),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env_for(),
        check=False,
    )
    assert (p.returncode, p.stdout, p.stderr) == (0, "", "")


def test_new_sessions_never_start_a_removed_hook():
    text = (HOOKS / "hooks.json").read_text(encoding="utf-8")
    assert not [name for name in REMOVED if name in text]


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
@pytest.mark.parametrize("cmd", ["cat ~/.ssh/id_rsa", "pip install requests"])
def test_the_shell_guards_still_block_without_the_removed_hooks(tool, cmd, tmp_path):
    # guard_bash importing a stub would crash it: every shell guard off at once
    payload = {**bash(cmd, cwd=tmp_path), "tool_name": tool}
    assert decision("guard_bash.py", payload, home=tmp_path) == "block"
