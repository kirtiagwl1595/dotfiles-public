#!/usr/bin/env python3
"""Copy the project standard into a folder, so that every AI coding tool reads the same rules.

  scaffold.py <python|rust|other> DIR [--private] [--evals]    a new project
  scaffold.py <python|rust|other> DIR --existing [--private]   a repo that has code
  scaffold.py <python|rust|other> DIR --existing --only FILE   one file of the standard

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
import sys
from pathlib import Path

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
    parser.add_argument("kind", choices=KINDS)
    parser.add_argument("dir", type=Path)
    parser.add_argument(
        "--private", action="store_true", help="it handles private data"
    )
    parser.add_argument(
        "--evals", action="store_true", help="python only: golden examples, for an LLM"
    )
    parser.add_argument("--existing", action="store_true", help="the repo has code")
    parser.add_argument("--only", metavar="FILE", help="add this one file")
    parser.add_argument(
        "--check", action="store_true", help="print the report, write nothing"
    )
    args = parser.parse_args(argv)
    if args.evals and args.kind != "python":
        parser.error("--evals is for python only")
    return parser, args


def main(argv=None, windows=None):
    if windows is None:
        windows = os.name == "nt"
    parser, args = options(argv)
    root = args.dir.expanduser().resolve()
    files = wanted(args.kind, args.private, args.existing, windows, args.evals)
    if args.only:
        if args.only not in files:
            parser.error(f"{args.only}: not a file that this command can add")
        files = {args.only: files[args.only]}
    for rel in files:
        if link := linked(root, rel):
            parser.error(f"{link.as_posix()} is or is below a symlink, nothing written")
    active = {args.kind}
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
    if args.check or args.only:
        return  # the advice below is for a project that now has the standard

    config = (root / CONFIG).read_text(encoding="utf-8", errors="replace")
    if args.private and f"id: {CHECK}" not in config:
        block = TEMPLATES / "private" / CHECK_FILE
        print(
            f"! {CONFIG} was kept without {CHECK}: add {block.as_posix()}",
            file=sys.stderr,
        )
    if not (root / "AGENTS.md").exists():
        print("! AGENTS.md is missing: write it for this repo", file=sys.stderr)
    print("  next: uvx pre-commit install (the commit checks are off until then)")


if __name__ == "__main__":
    try:
        main()
    except OSError as e:
        sys.exit(f"scaffold.py: {e}")
