#!/usr/bin/env python3
"""Copy the project standard into a folder, so that every AI coding tool reads the same rules.

  scaffold.py <python|rust|other> DIR [--private]              a new project
  scaffold.py <python|rust|other> DIR --existing [--private]   a repo that has code

`--check` prints the report and writes nothing. It never overwrites a file that has content:
`+` marks a new file, `=` a kept one. A template line that ends in
`<!-- if private -->` or `<!-- if python -->` stays only in that case. The new-project and
setup-repo skills call it. Standard library only, Python 3.9+. Native Windows has no sandbox,
so a project there gets no .claude/settings.json: its Bash allow rules would run commands with
no question.

Start it through the plugin's Python launcher (Windows: `python3` can be the Store stub):
  bash "${CLAUDE_PLUGIN_ROOT}/hooks/py.sh" ../scaffold.py python DIR
"""

import argparse
import os
import re
import sys
from pathlib import Path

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
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.name != ".DS_Store" and "__pycache__" not in p.parts
    }


def wanted(kind, private, existing, windows):
    """{relative path: template text} for this kind of project."""
    files = tree("common")
    own = tree(KINDS[kind])
    if existing:
        # AGENTS.md needs the repo's real commands, and CLAUDE.md must not import a missing file
        del files["CLAUDE.md"]
        own = {k: v for k, v in own.items() if k == "tests/test_docs.py"}
        # The checks with no language: old code may not pass a test run or a lint yet
        own[CONFIG] = tree(KINDS["other"])[CONFIG]
    files.update(own)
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


def main(argv=None, windows=None):
    if windows is None:
        windows = os.name == "nt"
    parser = argparse.ArgumentParser(
        prog="scaffold.py", description=__doc__.splitlines()[0]
    )
    parser.add_argument("kind", choices=KINDS)
    parser.add_argument("dir", type=Path)
    parser.add_argument(
        "--private", action="store_true", help="it handles private data"
    )
    parser.add_argument("--existing", action="store_true", help="the repo has code")
    parser.add_argument(
        "--check", action="store_true", help="print the report, write nothing"
    )
    args = parser.parse_args(argv)

    root = args.dir.expanduser().resolve()
    files = wanted(args.kind, args.private, args.existing, windows)
    for rel in files:
        if link := linked(root, rel):
            parser.error(f"{link.as_posix()} is or is below a symlink, nothing written")
    active = {args.kind} | ({"private"} if args.private else set())
    for rel, text in files.items():
        path = root / rel
        # `uv init` leaves an empty README.md: there is nothing in it to keep
        if path.exists() and (path.stat().st_size or not text):
            print(f"  = {rel}")
            continue
        if not args.check:
            path.parent.mkdir(parents=True, exist_ok=True)
            # open(), not write_text(newline=): that needs Python 3.10
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(render(text, root.name, active))
        print(f"  + {rel}")
    if args.check:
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
