"""Which .md files the project standard has, and what each one still needs in a repo (D40).

repo_setup.py checks a repo with it, and scaffold.py asks it for a doc that has another name.
The list is every .md file in the template folders, so a new template needs no change here.
It only reads what the caller gives it. Standard library only, Python 3.9+.
"""

import re
from pathlib import Path, PurePosixPath

TEMPLATES = Path(__file__).resolve().parent / "templates"
BACKLOG = "docs/backlog.md"
RULES = [
    "CLAUDE.md",
    "AGENTS.md",
    BACKLOG,
]  # every repo needs these, so they come first
INDEX = "docs/README.md"
# A repo with both said yes to the standard docs. One alone can be a doc of its own
STANDARD = {"ARCHITECTURE.md", INDEX}
PLACEHOLDER = "Planned (M1)"
CONFIG, DATA_CHECK = ".pre-commit-config.yaml", "id: no-data-files"

# Where a doc with another name counts. Deeper files belong to something else
FOLDERS = {".", "docs", ".github"}
TEXT = {"", ".md", ".markdown", ".txt", ".rst", ".adoc"}
SAME_AS = {"backlog": {"backlog", "todo", "todos", "tasks"}}
# In another folder these are a different file: a README or the rules of that folder, and a
# DESIGN.md at the root can be the visual design that UI tools read
OWN_FOLDER = {"readme", "claude", "agents", "design"}
# Git hosts read these under more than one name: a rename helps nobody
ANY_NAME = {"README.md", ".github/pull_request_template.md"}


def other_names(rel, files):
    """The files that are the doc `rel` under another name."""
    want = PurePosixPath(rel)
    if want.suffix != ".md":
        return []
    stem = want.stem.lower()
    folders = {str(want.parent)} if stem in OWN_FOLDER else FOLDERS
    return sorted(
        name
        for name in map(str, files)
        if name != rel
        and str(PurePosixPath(name).parent) in folders
        and PurePosixPath(name).suffix.lower() in TEXT
        and PurePosixPath(name).stem.lower() in SAME_AS.get(stem, {stem})
    )


def templates():
    """{relative path: [(template folder, text)]} for each .md file of the standard."""
    found = {}
    for path in sorted(TEMPLATES.glob("*/**/*.md")):
        folder, _, rel = path.relative_to(TEMPLATES).as_posix().partition("/")
        found.setdefault(rel, []).append((folder, path.read_text(encoding="utf-8")))
    first = [rel for rel in RULES if rel in found]
    return {rel: found[rel] for rel in [*first, *(r for r in found if r not in first)]}


def names(text, rel, index):
    """True where `text` names the doc: by its path, or in the docs map also by a relative one."""
    if index:
        path = rel.removeprefix("docs/")
        return bool(re.search(rf"(?<![\w-]){re.escape(path)}", text))
    return bool(re.search(rf"(?<![\w/.-])(?:\./)?{re.escape(rel)}", text))


def placeholders(versions):
    """The lines of the template that a person must replace."""
    return {
        line.strip()
        for _, text in versions
        for line in text.splitlines()
        if PLACEHOLDER in line
    }


def check(files, read):
    """{doc: what it needs, '' when it is in order}. `read` gives the text of a file in `files`."""
    have, standard, found = set(files), templates(), {}
    private = "docs/threat-model.md" in have or (
        CONFIG in have and DATA_CHECK in read(CONFIG)
    )
    # A missing map or rules file is one fault, not one for each doc
    maps = [
        (f"not {verb} in {rel}", read(rel), standard[rel], rel == INDEX)
        for verb, rel in (("listed", INDEX), ("named", "AGENTS.md"))
        if rel in have
    ]
    for rel, versions in standard.items():
        if versions[0][0] == "private" and not private:
            continue
        if rel not in have:
            others = other_names(rel, have)
            known = others and rel in ANY_NAME
            missing = f"named {', '.join(others)}" if others else "missing"
            found[rel] = "" if known else missing
            continue
        faults = [
            fault
            for fault, text, template, index in maps
            if any(names(t, rel, index) for _, t in template)
            and not names(text, rel, index)
        ]
        stubs = placeholders(versions)
        if stubs and stubs & {line.strip() for line in read(rel).splitlines()}:
            faults.append("not filled in")
        found[rel] = "; ".join(faults)
    return found


def rank(why):
    """0 for a doc in order, then a doc with a fault, another name, no doc."""
    if not why:
        return 0
    return 3 if why == "missing" else 2 if why.startswith("named ") else 1


def to_fix(found):
    """One phrase for each doc to fix, for the note of `plan` and `apply`.

    A repo without the standard docs is asked only for RULES, and its docs map is its own: the
    standard is an offer, and a "no" must not come back at each run.
    """
    every = all(rank(found.get(rel, "missing")) < 2 for rel in STANDARD)
    phrases = []
    for rel, why in found.items():
        faults = [
            x
            for x in why.split("; ")
            if x and (every or not x.startswith("not listed"))
        ]
        if faults and (every or rel in RULES):
            fault = " and ".join(faults)
            phrases.append(f"no {rel}" if why == "missing" else f"{rel} is {fault}")
    return phrases


def check_team(root):
    """What your own file in a team repo needs. The names and docs of the team are theirs."""
    mine = root / "CLAUDE.local.md"
    if not mine.is_file():
        return "missing"
    # Claude Code skips AGENTS.md when a CLAUDE.local.md exists
    lost = (root / "AGENTS.md").is_file() and not (root / "CLAUDE.md").is_file()
    if lost and not re.search(
        r"@(\./)?AGENTS\.md", mine.read_text(encoding="utf-8", errors="replace")
    ):
        return "no `@AGENTS.md` line"
    return ""
