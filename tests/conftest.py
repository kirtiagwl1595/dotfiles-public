"""Shared test setup."""

import os
import re
import subprocess

import pytest


def _forget_the_callers_repo():
    """A git hook (pre-push) exports GIT_DIR, GIT_INDEX_FILE and more.

    Inherited, they point every `git -C <tmp>` in the tests at the real repo.
    Git names its repo-local variables itself.
    """
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    names = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"],
        env=clean,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    for name in list(os.environ):
        if name in names or re.fullmatch(r"GIT_CONFIG_(KEY|VALUE)_\d+", name):
            del os.environ[name]


_forget_the_callers_repo()


@pytest.fixture(autouse=True)
def machine_free_git(monkeypatch, tmp_path_factory):
    """Throwaway test repos must not take settings from the developer's own git config:
    no signing key (a sandbox can hide it), and no global ignore file, which can ignore the
    very files a test commits. A real empty file: `git add` on Windows stops at "nul", and an
    empty value would not survive in a Windows environment."""
    no_ignore = tmp_path_factory.getbasetemp() / "empty-gitignore"
    no_ignore.touch()
    pairs = [
        ("commit.gpgsign", "false"),
        ("core.excludesFile", no_ignore.as_posix()),
        # Else a commit starts git in the background, and its lock file comes and goes
        ("maintenance.auto", "false"),
    ]
    monkeypatch.setenv("GIT_CONFIG_COUNT", str(len(pairs)))
    for i, (key, value) in enumerate(pairs):
        monkeypatch.setenv(f"GIT_CONFIG_KEY_{i}", key)
        monkeypatch.setenv(f"GIT_CONFIG_VALUE_{i}", value)
