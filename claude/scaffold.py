#!/usr/bin/env python3
"""Copy the project standard into a folder, so that every AI coding tool reads the same rules.

  scaffold.py <python|rust|other> DIR [--private] [--evals]    a new project
  scaffold.py <python|rust|other> DIR --existing [--private]   a repo that has code
  scaffold.py <python|rust|other> DIR --existing --only FILE   one file of the standard
  scaffold.py <python|rust|node|other> DIR --ci [--server github|gitlab] [--team]   only the local CI (D48)

`--check` prints the report and writes nothing. It never overwrites a file that has content:
`+` marks a new file, `=` a kept one. With --existing, a doc that the repo has under another
name (`TODO.md` for the backlog) is not added a second time (D40). A template line that ends in
`<!-- if private -->`, `<!-- if evals -->` or `<!-- if python -->` stays only in that case.
The new-project and setup-repo skills and `newproj` call it. Standard library only, Python 3.9+. Native Windows has no sandbox,
so a project there gets no .claude/settings.json: its Bash allow rules would run commands with
no question.

Start it through the plugin's Python launcher (Windows: `python3` can be the Store stub):
  bash "${CLAUDE_PLUGIN_ROOT}/hooks/py.sh" ../scaffold.py python DIR
"""

import argparse
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import setup_ci
import setup_docs

TEMPLATES = Path(__file__).resolve().parent / "templates"
KINDS = {"python": "project", "rust": "rust-project", "other": "other-project"}
CONFIG = ".pre-commit-config.yaml"
CHECK = "no-data-files"
CHECK_FILE = f"pre-commit-{CHECK}.yaml"  # a block for CONFIG, not a file of the project
ALLOW_RULES = ".claude/settings.json"
TAG = re.compile(r" *<!-- if (\w+) -->$")


def render(text, name, active):
    """The template text for this project: tagged lines kept or dropped, the name filled in."""
    lines = []
    for line in text.splitlines():
        tag = TAG.search(line)
        if tag and tag.group(1) not in active:
            continue
        lines.append(TAG.sub("", line).replace("<name>", name))
    return "".join(f"{line}\n" for line in lines)


def tree(folder):
    """{relative path with forward slashes: text} for each file of one template folder."""
    root = TEMPLATES / folder
    return {
        p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
        # As text: Windows sorts a Path without letter case, so the order would differ there
        for p in sorted(root.rglob("*"), key=Path.as_posix)
        if p.is_file() and p.name != ".DS_Store" and "__pycache__" not in p.parts
    }


def wanted(kind, private, existing, windows, evals=False):
    """{relative path: template text} for this kind of project."""
    files = tree("common")
    own = tree(KINDS[kind])
    if existing:
        # AGENTS.md needs the repo's real commands, and CLAUDE.md must not import a missing file
        del files["CLAUDE.md"]
        own = {
            k: v
            for k, v in own.items()
            if k == "tests/test_docs.py" or k.startswith("evals/")
        }
        # The checks with no language: old code may not pass a test run or a lint yet
        own[CONFIG] = tree(KINDS["other"])[CONFIG]
    else:
        # The hook and its script come together, or neither: a hook with no script stops each push
        own[CONFIG] += setup_ci.hook()
        own[setup_ci.SCRIPT] = setup_ci.script(kind)
        own[setup_ci.ATTRIBUTES] = f"{setup_ci.LF_RULE}\n"
    files.update(own)
    if not evals:  # a folder with no job misleads the next reader
        files = {k: v for k, v in files.items() if not k.startswith("evals/")}
    if private:
        files.update(tree("private"))
        block = files.pop(CHECK_FILE)
        files[CONFIG] += block
    if windows:
        files.pop(ALLOW_RULES, None)
    return files


def text_of(path):
    """The text of a file of the project, or '' when it is not there."""
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def ci_files(root, kind, server, team):
    """{relative path: text} of the local CI, and of the server job that calls the same script."""
    package = text_of(root / "package.json")
    if team:  # one file, which the global gitignore keeps out of Git
        return {setup_ci.LOCAL_SCRIPT: setup_ci.script(kind, package, local=True)}
    files = {
        setup_ci.SCRIPT: setup_ci.script(kind, package),
        CONFIG: tree(KINDS["other"])[CONFIG] + setup_ci.hook(),
        setup_ci.ATTRIBUTES: f"{setup_ci.LF_RULE}\n",
    }
    if server:
        job = (setup_ci.CI / f"{server}.yml").read_text(encoding="utf-8")
        files[setup_ci.SERVERS[server]] = job.replace(
            "<default-branch>", default_branch(root)
        )
    return files


def default_branch(root):
    """The branch that a pull request targets. `main` when Git does not say."""
    head = subprocess.run(
        ["git", "-C", str(root), "symbolic-ref", "-q", "refs/remotes/origin/HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    ).stdout.strip()
    return head.replace("refs/remotes/origin/", "", 1) or "main"


def tools_advice(root, team):
    """What the Python list of checks needs here: without it, the first push stops."""
    gaps = setup_ci.python_gaps(
        text_of(root / "pyproject.toml"), (root / "uv.lock").is_file()
    )
    if not gaps:
        return
    if team:
        fix = f"change the list CHECKS in {setup_ci.LOCAL_SCRIPT} to the commands of this repo"
    else:
        tools = [g for g in gaps if g != "uv.lock"]
        fix = f"uv add --dev {' '.join(tools)}" if tools else "uv lock"
    print(
        f"! the Python checks need {', '.join(gaps)}, not found here: {fix}",
        file=sys.stderr,
    )


def ci_advice(root, server):
    """What a kept file still needs. This script never changes a file that has content."""
    if not setup_ci.stages(text_of(root / CONFIG)):
        print(
            f"! {CONFIG} was kept and does not run {setup_ci.SCRIPT}. Add at the top:\n"
            "default_install_hook_types: [pre-commit, pre-push]\n"
            "default_stages: [pre-commit]\n"
            f"and at the end:\n{setup_ci.hook()}",
            file=sys.stderr,
        )
    if not setup_ci.keeps_lf(text_of(root / setup_ci.ATTRIBUTES)):
        print(
            f"! {setup_ci.ATTRIBUTES} was kept: add the line `{setup_ci.LF_RULE}`, "
            "or bash on Windows cannot run the script",
            file=sys.stderr,
        )
    if not setup_ci.list_of(text_of(root / setup_ci.SCRIPT)):
        print(
            f"! {setup_ci.SCRIPT}: the list CHECKS is empty, add the commands of this repo",
            file=sys.stderr,
        )
    folder = root / ".github" / "workflows"
    others = sorted(p.name for p in folder.glob("*.y*ml") if p.name != "ci.yml")
    if server == "github" and others:
        print(
            f"! this repo has other workflows ({', '.join(others)}): do not run a check twice",
            file=sys.stderr,
        )


def linked(root, rel):
    """The path of `rel` if a symlink or a junction is on the way: a write could leave the project."""
    path = root / rel
    return path if path.resolve() != path else None


def present(root):
    """The files that can be a doc under another name."""
    return [
        p.relative_to(root).as_posix()
        for folder in sorted(setup_docs.FOLDERS)
        if (root / folder).is_dir()
        for p in (root / folder).iterdir()
        if p.is_file()
    ]


def kept(path, rel, text, here):
    """True, with its report line, where the repo has this file, also under another name."""
    # `uv init` leaves an empty README.md: there is nothing in it to keep
    if path.exists() and (path.stat().st_size or not text):
        print(f"  = {rel}")
        return True
    others = setup_docs.other_names(rel, here)
    if not others:
        return False
    print(f"  = {rel} (here as {', '.join(others)})")
    if rel not in setup_docs.ANY_NAME:
        move = f"git mv {shlex.quote(others[0])} {rel}"
        if not path.parent.is_dir():
            move = f"mkdir -p {Path(rel).parent.as_posix()} && {move}"
        print(
            f"! {rel} not added: {others[0]} has another name, and links to {rel} fail until you rename it: {move}",
            file=sys.stderr,
        )
    return True


def options(argv):
    """(the parser, the arguments): a combination with no meaning is an error."""
    parser = argparse.ArgumentParser(
        prog="scaffold.py", description=__doc__.splitlines()[0]
    )
    parser.add_argument("kind", choices=[*KINDS, "node"], help="node: only with --ci")
    parser.add_argument("dir", type=Path)
    parser.add_argument(
        "--private", action="store_true", help="it handles private data"
    )
    parser.add_argument(
        "--evals", action="store_true", help="python only: golden examples, for an LLM"
    )
    parser.add_argument("--existing", action="store_true", help="the repo has code")
    parser.add_argument("--ci", action="store_true", help="only the local CI")
    parser.add_argument(
        "--server",
        choices=setup_ci.SERVERS,
        help="with --ci: also a job on the Git server",
    )
    parser.add_argument(
        "--team",
        action="store_true",
        help=f"with --ci: only {setup_ci.LOCAL_SCRIPT}, which stays out of Git",
    )
    parser.add_argument("--only", metavar="FILE", help="add this one file")
    parser.add_argument(
        "--check", action="store_true", help="print the report, write nothing"
    )
    args = parser.parse_args(argv)
    if args.evals and args.kind != "python":
        parser.error("--evals is for python only")
    if (args.server or args.team or args.kind == "node") and not args.ci:
        parser.error("--server, --team and the kind node go with --ci")
    if args.ci and (args.private or args.existing or args.evals):
        parser.error("--ci goes with --server, --team, --check and --only")
    if args.server and args.team:
        parser.error("--team keeps every file out of Git, so it has no --server")
    return parser, args


def advice(root, args):
    """What is still to do after the files are written."""
    if args.kind == "python" and not args.existing:
        tools_advice(root, args.team)
    if args.team:
        return
    if args.ci:
        ci_advice(root, args.server)
        print("  next: uvx pre-commit install --allow-missing-config")
        return
    if args.private and f"id: {CHECK}" not in text_of(root / CONFIG):
        block = TEMPLATES / "private" / CHECK_FILE
        print(
            f"! {CONFIG} was kept without {CHECK}: add {block.as_posix()}",
            file=sys.stderr,
        )
    if not (root / "AGENTS.md").exists():
        print("! AGENTS.md is missing: write it for this repo", file=sys.stderr)
    print("  next: uvx pre-commit install (the commit checks are off until then)")


def main(argv=None, windows=None):
    if windows is None:
        windows = os.name == "nt"
    parser, args = options(argv)
    root = args.dir.expanduser().resolve()
    if args.ci:
        files = ci_files(root, args.kind, args.server, args.team)
    else:
        files = wanted(args.kind, args.private, args.existing, windows, args.evals)
    if args.only:
        if args.only not in files:
            parser.error(f"{args.only}: not a file that this command can add")
        files = {args.only: files[args.only]}
    for rel in files:
        if link := linked(root, rel):
            parser.error(f"{link.as_posix()} is or is below a symlink, nothing written")
    active = {args.kind}
    if args.kind != "other":
        active.add("known")  # a language that the server templates know
    active |= {name for name in ("private", "evals") if getattr(args, name)}
    here = present(root) if args.existing else []
    for rel, text in files.items():
        path = root / rel
        if kept(path, rel, text, here):
            continue
        if not args.check:
            path.parent.mkdir(parents=True, exist_ok=True)
            # open(), not write_text(newline=): that needs Python 3.10
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(render(text, root.name, active))
        print(f"  + {rel}")
    if not (args.check or args.only):
        advice(root, args)


if __name__ == "__main__":
    try:
        main()
    except OSError as e:
        sys.exit(f"scaffold.py: {e}")
