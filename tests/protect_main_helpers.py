"""Shared by the tests of the protect-main Git hook. No test here touches the real home folder."""

import contextlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from hookrun import ROOT, env_for

SCRIPT = ROOT / "git" / "protect-main.sh"
WIN = sys.platform == "win32"


def load_install():
    spec = importlib.util.spec_from_file_location("install_pm", ROOT / "install.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


INSTALL = load_install()


def git_version(git):
    out = subprocess.run(
        [git, "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    return tuple(map(int, re.search(r"(\d+)\.(\d+)", out).groups()))


def _posix_shell():
    """sh, on Windows the one of Git: it runs the hooks there, and it may not be on PATH."""
    if not WIN:
        return shutil.which("sh")
    exec_path = subprocess.run(
        ["git", "--exec-path"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout.strip()
    # <Git>/mingw64/libexec/git-core; <Git>/bin/sh.exe also puts the Unix tools on PATH
    return str(Path(exec_path).parents[2] / "bin" / "sh.exe")


SH = _posix_shell()
needs_config_hooks = pytest.mark.skipif(
    git_version("git") < INSTALL.PROTECT_GIT,
    reason="Git older than 2.54 runs no hook from its config: there is no hook to test",
)


def quoted(text):
    """A value for a Git config file."""
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def make_home(home):
    """A HOME with a copy of the script and a global config that names it, as install.py
    writes it, plus git/config.shared. Returns (the values of a Claude session, the script)."""
    script = home / "clone" / "git" / "protect-main.sh"
    script.parent.mkdir(parents=True)
    shutil.copyfile(SCRIPT, script)
    hooks = home / "protect-main.gitconfig"
    hooks.write_text(INSTALL.protect_config(script.as_posix()), encoding="utf-8")
    shared = (ROOT / "git" / "config.shared").as_posix()
    config = home / ".gitconfig"
    config.write_text(
        f"[include]\n\tpath = {quoted(hooks.as_posix())}\n\tpath = {quoted(shared)}\n"
        "[user]\n\tname = t\n\temail = t@example.com\n",
        encoding="utf-8",
    )
    values = env_for(
        home=home,
        XDG_CONFIG_HOME=str(home / ".config"),
        GIT_CONFIG_GLOBAL=str(config),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_EDITOR="true",
        CLAUDECODE="1",
        # The test repos are in a temp folder, which the hook would else leave alone
        PROTECT_MAIN_IN_TEMP="1",
        PY=Path(sys.executable).as_posix(),
    )
    return values, script


@contextlib.contextmanager
def no_sharing(path):
    """Windows: open the file so that no other program can open it."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    # GENERIC_READ, no sharing, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL
    handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
    assert handle != wintypes.HANDLE(-1).value, ctypes.get_last_error()
    try:
        yield
    finally:
        kernel.CloseHandle(handle)


@contextlib.contextmanager
def locked(path):
    """Windows: lock the bytes of the file, so that another program can open it, not read it."""
    import msvcrt

    size = path.stat().st_size
    with path.open("r+b") as f:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, size)
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, size)


@contextlib.contextmanager
def no_read_right(path):
    """macOS and Linux: take the read right away."""
    if os.geteuid() == 0:
        pytest.skip("root reads each file")
    mode = path.stat().st_mode
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(mode)


@contextlib.contextmanager
def unreadable(path):
    """The sh that runs the hook cannot read the file at `path` inside this block. It proves
    that first: else a test could pass or fail for a script that sh did read."""
    said = []
    for way in (no_sharing, locked) if WIN else (no_read_right,):
        with way(path):
            read = subprocess.run(
                [SH, "-c", 'cat "$1"', "sh", path.as_posix()],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if read.returncode != 0:
                yield
                return
            said.append(f"{way.__name__}: sh read {len(read.stdout)} characters")
    pytest.fail(f"no way to make {path.name} unreadable: {said}")


def link_folder(link, target):
    """A link to a folder. Windows without the right to make symlinks gets a junction."""
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        if not WIN:
            raise
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
