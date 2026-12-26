"""claude/evals/run.sh: which plugin `claude plugin eval` runs against."""

import subprocess
import sys
from pathlib import Path

import pytest
from hookrun import ROOT

CLAUDE = ROOT / "claude"
RUNNER = CLAUDE / "evals/run.sh"
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="run.sh is not for Windows")


def runner(tmp_path, *args):
    """run.sh with a `claude` stub that prints its arguments, so no eval runs."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "claude"
    stub.write_text('#!/bin/sh\necho "$@"\n', encoding="utf-8")
    stub.chmod(0o755)
    return subprocess.run(
        ["bash", str(RUNNER), *args],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path)},
    )


@POSIX
def test_the_default_plugin_is_safe_lean(tmp_path):
    p = runner(tmp_path)
    assert p.returncode == 0, p.stderr
    assert p.stdout.split()[:3] == ["plugin", "eval", str(CLAUDE)]


@POSIX
def test_plugin_picks_the_plugin_and_is_not_passed_on(tmp_path):
    # `claude plugin eval` reads one plugin's own evals/: a writing-skills case needs writing-skills
    plugin = tmp_path / "other"
    plugin.mkdir()
    p = runner(tmp_path, "--case", "x", "--plugin", str(plugin), "--runs", "3")
    assert p.returncode == 0, p.stderr
    words = p.stdout.split()
    assert words[2] == str(plugin.resolve()) and "--plugin" not in words
    assert words[-4:] == ["--case", "x", "--runs", "3"]


@POSIX
@pytest.mark.parametrize("args", [["--plugin", "/no/such/plugin"], ["--plugin"]])
def test_a_bad_plugin_gets_a_message_and_exit_2(tmp_path, args):
    p = runner(tmp_path, *args)
    assert (p.returncode, p.stdout) == (2, ""), p.stdout
    assert p.stderr.startswith("run.sh: ")


def tracked_cases(evals):
    """The folders under `evals` that hold a file that git does not ignore.

    Ignored leftovers (eval results, tool caches) are not cases."""
    files = subprocess.run(
        [
            "git",
            "-C",
            str(evals),
            "ls-files",
            "--cached",
            "--others",
            "--exclude-standard",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout.splitlines()  # paths relative to `evals`
    names = {Path(f).parts[0] for f in files if len(Path(f).parts) > 1}
    return sorted(evals / n for n in names if (evals / n).exists())


def test_an_ignored_leftover_folder_is_not_an_eval_case(tmp_path):
    evals = tmp_path / "evals"
    for rel in ("real-case/prompt.md", "results/run1/report.html", "run.sh"):
        (evals / rel).parent.mkdir(parents=True, exist_ok=True)
        (evals / rel).write_text("x", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("evals/results/\n", encoding="utf-8")
    assert tracked_cases(evals) == [evals / "real-case"]


@pytest.mark.parametrize("case", tracked_cases(CLAUDE / "evals"), ids=lambda p: p.name)
def test_every_eval_case_has_a_prompt_graders_and_its_scaffold(case):
    # `claude plugin eval` needs a prompt to run a case; a case without one is never checked
    assert (case / "prompt.md").is_file(), f"{case.name}: no prompt.md"
    assert any((case / "graders").glob("*.md")), f"{case.name}: no grader"
    spec = case / "case.yaml"
    if spec.is_file():
        for line in spec.read_text(encoding="utf-8").splitlines():
            key, _, value = line.strip().partition(":")
            if key == "scaffold_script":
                assert (case / value.strip()).is_file(), f"{case.name}: {value}"
