"""Run install.py on a fake home with fake package managers on PATH.

No test may install a package, change PATH or write to the real home folder: every
manager is a stub that only logs its command line to $FAKE_LOG.
"""

import os
import shutil
import subprocess
import sys

from hookrun import ROOT, env_for

INSTALL = ROOT / "install.py"
WIN = sys.platform == "win32"

POSIX_STUB = """#!/bin/sh
echo "$(basename "$0") $*" >> "$FAKE_LOG"
if [ -n "$FAKE_FAIL" ]; then
  case "$*" in *"$FAKE_FAIL"*) exit 1 ;; esac
fi
exit 0
"""
WINDOWS_STUB = '@echo off\r\n>>"%FAKE_LOG%" echo %~n0 %*\r\nexit /b 0\r\n'


def fake_tool(bin_dir, name):
    """A program called `name` that logs its arguments and succeeds."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    if WIN:
        path = bin_dir / f"{name}.cmd"
        path.write_bytes(WINDOWS_STUB.encode())
    else:
        path = bin_dir / name
        path.write_text(POSIX_STUB, encoding="utf-8")
        path.chmod(0o755)
    return path


CLAUDE_STUB = """import pathlib, sys
here = pathlib.Path(__file__).parent
words = " ".join(sys.argv[1:])
with open(here / "claude.log", "a", encoding="utf-8") as f:
    f.write(words + "\\n")
if words in ("plugin list", "plugin marketplace list"):
    sys.stdout.buffer.write((here / "list.txt").read_bytes())
if words.startswith("plugin uninstall "):
    print("uninstall says no")
    sys.exit(UNINSTALL_EXIT)
"""


def fake_claude(tmp_path, listed="", uninstall_exit=0):
    """(folder for PATH, log) of a claude that logs each call and lists `listed` as installed."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "stub.py"
    script.write_text(
        CLAUDE_STUB.replace("UNINSTALL_EXIT", str(uninstall_exit)), encoding="utf-8"
    )
    (bin_dir / "list.txt").write_text(listed + "\n", encoding="utf-8")
    if WIN:  # npm installs claude as a .cmd file too
        text = f'@"{sys.executable}" "{script}" %*\r\n'
        (bin_dir / "claude.cmd").write_bytes(text.encode())
    else:
        stub = bin_dir / "claude"
        stub.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8"
        )
        stub.chmod(0o755)
    return bin_dir, bin_dir / "claude.log"


def fake_managers(tmp_path, *names):
    bin_dir = tmp_path / "fakebin"
    for name in names:
        fake_tool(bin_dir, name)
    return bin_dir


def calls(tmp_path):
    log = tmp_path / "fake.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def run_install(
    home, *args, answers=None, bin_dir=None, only_bin=False, extra_env=None
):
    """(exit code, output). answers=None closes stdin, like a CI job."""
    tmp = home.parent
    env = env_for(home=home)
    env.pop("GIT_CONFIG_GLOBAL", None)
    env["FAKE_LOG"] = str(tmp / "fake.log")
    env["DOTFILES_PACKAGES_DIR"] = str(tmp / "pkgdir")
    if bin_dir is not None:
        old = "" if only_bin else os.pathsep + env["PATH"]
        env["PATH"] = str(bin_dir) + old
    env.update(extra_env or {})
    p = subprocess.run(
        [sys.executable, str(INSTALL), "--skip-tools", "--skip-plugin", *args],
        input=answers,
        stdin=subprocess.DEVNULL if answers is None else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
        timeout=60,
    )
    return p.returncode, p.stdout + p.stderr


def home_of(tmp_path):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return home


# Files a program that install.py starts keeps in the home folder by itself. install.py writes none of them.
SHIM_CACHE = "Library/Caches/com.apple.python"  # Apple's /usr/bin python3 shim (macOS)
# pwsh and powershell write start-up data when install.py asks them for $PROFILE (Windows)
POWERSHELL_CACHES = (
    "AppData/Local/Microsoft/PowerShell/StartupProfileData-NonInteractive",
    "AppData/Local/Microsoft/Windows/PowerShell/StartupProfileData-NonInteractive",
)


def left_over(home):
    """Every path in the home folder, except what a started program caches on its own.

    Only those exact files and the folders that lead to them are skipped: a real write by
    install.py anywhere else, also elsewhere in AppData or Library, still shows."""
    own = set(POWERSHELL_CACHES) | {"AppData/Roaming"}  # PowerShell makes it, empty
    for path in POWERSHELL_CACHES + (SHIM_CACHE,):
        parts = path.split("/")
        own.update("/".join(parts[:i]) for i in range(1, len(parts)))
    found = []
    for p in home.rglob("*"):
        x = p.relative_to(home).as_posix()
        if x not in own and not (x + "/").startswith(SHIM_CACHE + "/"):
            found.append(x)
    return sorted(found)


def clone(tmp_path):
    """A copy of what install.py needs, so that a test can change the plugin or the rules."""
    repo = tmp_path / "clone"
    skip = shutil.ignore_patterns("__pycache__")
    shutil.copytree(ROOT / "claude", repo / "claude", ignore=skip)
    shutil.copytree(ROOT / "packages", repo / "packages", ignore=skip)
    shutil.copyfile(INSTALL, repo / "install.py")
    return repo
