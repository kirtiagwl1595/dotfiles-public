"""The hook scripts that 0.5.0 left empty are gone, and the shell guards work without them."""

import pytest
from hookrun import HOOKS, bash, decision

REMOVED = (
    "guard_loop.py",
    "loop_hook.py",
    "graphify_hint.sh",
    "churn_watch.py",
    "coach_prompt.py",
    "guard_egm.py",
)


@pytest.mark.parametrize("name", REMOVED)
def test_a_removed_hook_is_gone(name):
    assert not (HOOKS / name).exists()


def test_no_hook_file_names_a_removed_hook():
    stems = [name.rsplit(".", 1)[0] for name in REMOVED]
    for f in HOOKS.iterdir():
        if f.is_file():
            text = f.read_text(encoding="utf-8")
            assert not [s for s in stems if s in text], f.name


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
@pytest.mark.parametrize("cmd", ["cat ~/.ssh/id_rsa", "pip install requests"])
def test_the_shell_guards_still_block_without_the_removed_hooks(tool, cmd, tmp_path):
    payload = {**bash(cmd, cwd=tmp_path), "tool_name": tool}
    assert decision("guard_bash.py", payload, home=tmp_path) == "block"
