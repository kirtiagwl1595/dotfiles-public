"""Shared test setup."""

import os
import re
import subprocess
import zlib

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


# ── one part of the tests for each CI job ───────────────────────────────────
SHARD = re.compile(r"([1-9]\d?)/([1-9]\d?)")


def shard():
    """(part, parts) of TEST_SHARD, for example 1/3, or None: run every test."""
    text = os.environ.get("TEST_SHARD", "")
    if not text:  # the CI jobs of the other systems set it empty
        return None
    m = SHARD.fullmatch(text)
    if not m or int(m[1]) > int(m[2]):
        raise pytest.UsageError(f"TEST_SHARD={text}: write it as 1/3, 2/3 or 3/3")
    return int(m[1]), int(m[2])


def pytest_configure(config):
    shard()  # a bad value stops here, before a worker starts


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    """Keep the tests of this part. The test name decides, not its place in the list: 2 jobs
    can collect in another order, and a test could then run in none of them."""
    if not shard():
        return
    part, parts = shard()
    total = len(items)
    kept = [i for i in items if zlib.crc32(i.nodeid.encode()) % parts == part - 1]
    items[:] = kept
    counts = getattr(
        config, "workeroutput", config.__dict__
    )  # a worker of xdist prints nothing
    counts["shard_counts"] = (len(kept), total)


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node):
    counts = getattr(node, "workeroutput", {}).get("shard_counts")
    if counts:
        node.config.shard_counts = counts


def pytest_terminal_summary(terminalreporter, config):
    if shard():
        kept, total = getattr(config, "shard_counts", ("?", "?"))
        part = os.environ["TEST_SHARD"]
        terminalreporter.write_line(f"shard {part}: {kept} of {total} tests")
