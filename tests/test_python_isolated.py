"""Inline Python in shell code must not import from the current folder.

`python -c` searches the current folder first, and Claude Code starts a hook in the project
folder, outside the sandbox: a json.py in a cloned repo would run. `-I` stops that."""

import re

from hookrun import ROOT, git

# `python3 -c`, and the forms of this repo: $p, $py, "$venv_py" and PowerShell's `$exe @pre`
INLINE = re.compile(
    r"""(?:\bpython[\d.]*|"?\$\{?(?:\w*py|p|exe)\}?"?(?: @pre)?)((?: +-\w+(?: utf8)?)*? +-\w*c)\b"""
)
SKIP = ("tests/", "claude/evals/", "claude/templates/", "claude/plugins/anthropic")


def shell_code():
    files = git(ROOT, "ls-files", "*.sh", "*.ps1", "*.zshrc", "*hooks.json").split("\n")
    return [f for f in files if not f.startswith(SKIP)]


def inline_calls():
    return [
        (name, m[1])
        for name in shell_code()
        for line in (ROOT / name).read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
        for m in INLINE.finditer(line)
    ]


def test_the_pattern_finds_the_known_calls():
    """Else a new spelling would make the next test pass with nothing to check."""
    assert {name for name, _ in inline_calls()} >= {
        "claude/hooks/_py.sh",
        "claude/hooks/py.sh",
        "claude/hooks/test_gate.sh",
        "install.ps1",
        "install.sh",
        "scripts/check-package-names.sh",
        "scripts/skill-zip.sh",
    }


def test_inline_python_never_searches_the_current_folder():
    assert not [c for c in inline_calls() if not re.search(r" -[A-Za-z]*I", c[1])]


def test_pyrun_isolates_what_the_hooks_give_it():
    text = (ROOT / "claude" / "hooks" / "_py.sh").read_text(encoding="utf-8")
    assert '$p -I -X utf8 "$@"' in text
