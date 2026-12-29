"""What the folder rules (LAYOUT-RULES.md, D47) say about a repo, for the parts a program can check.

repo_setup.py checks a repo with it. It only reads what the caller gives it: a person decides
which folder needs a CONTEXT.md, and whether a folder has one job.
Standard library only, Python 3.9+.
"""

import posixpath
import re
from collections import namedtuple

from setup_docs import CONFIG, DATA_CHECK, names

ENTRY = "AGENTS.md"
MAX_LINES = 60
MAP, LOCAL_MAP = "docs/map", ".claude/map"  # the second one is for a team repo
EXCEPTIONS_FILE, EXCEPTIONS = "docs/README.md", "Layout exceptions"
CONTEXT_PARTS = ("Inputs", "Process", "Outputs", "Check")
CARD_PARTS = ("Also changes", "Does not change")
# A CONTEXT.md in these folders is sample text
SAMPLES = {"templates", "_templates", "fixtures", "output"}

CODE = re.compile(r"`([^`\n]+)`")
# A path of plain names. So no `~`, `*`, `<name>`, `$HOME`, URL or command
PLAIN = re.compile(r"(?:\.\.?/)*[\w.@+()\[\]-]+(?:/[\w.@+()\[\]-]+)*/?")
SUFFIX = re.compile(r"\.[A-Za-z]\w*$")
ITEM = re.compile(r"\s*[-*] +`([^`\n]+)`")
# `path` (`name`, `name`)
CITED = re.compile(r"`([^`\n]+)`(?: \((`[^`\n]+`(?:, *`[^`\n]+`)*)\))?")
LINK = re.compile(r"\]\((?!\w+:|#)([^)#\s]+)")
EXCEPTION = re.compile(r"\s*[-*] +`([^`\n]+)`: *(\S.*)")

# `name`: the file with the fault. `key`: what an exception names. `hard`: False for a hint
Fault = namedtuple("Fault", "name why key hard")


def sections(text):
    """{heading: its text} for each `## ` heading outside a code block."""
    found, name, fenced = {}, None, False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif line.startswith("## ") and not fenced:
            name = line[3:].strip()
            found[name] = []
            continue
        if name is not None:
            found[name].append(line)
    return {name: "\n".join(lines).strip() for name, lines in found.items()}


def is_path(token):
    """True for text that can only be a path: `a/b.py` or `a/b/`, not `origin/main`."""
    return bool(
        PLAIN.fullmatch(token)
        and "/" in token.rstrip("/")
        and (token.endswith("/") or SUFFIX.search(token))
    )


class Layout:
    """`files` are the names in the repo, and `read` gives the text of one.

    `ignored(path)`: Git ignores it, so it can be on the disk only.
    `newer(card, paths)`: the paths that changed after the card.
    """

    def __init__(self, files, read, ignored, newer, folder=MAP):
        self.files, self.read = set(files), read
        self.ignored, self.newer, self.folder = ignored, newer, folder
        self.folders = {
            "/".join(parts[:n])
            for parts in (name.split("/") for name in self.files)
            for n in range(1, len(parts))
        }
        self.faults = []

    def add(self, name, why, key=None, hard=True):
        fault = Fault(name, why, key or name, hard)
        if fault not in self.faults:
            self.faults.append(fault)

    def has(self, path, base=""):
        path = posixpath.normpath(posixpath.join(base, path))
        return path in self.files or path in self.folders or path == "."

    def is_ignored(self, path, base=""):
        full = posixpath.normpath(posixpath.join(base, path))
        if full.startswith(("..", "/")):
            return False
        return self.ignored(full + "/" if path.endswith("/") else full)

    def ends_with(self, path):
        """The path is there below another folder, as in a line about one part of the repo."""
        end = "/" + path.rstrip("/")
        return any(name.endswith(end) for name in self.files | self.folders)

    def entry(self):
        if ENTRY not in self.files:
            return self.add(ENTRY, "missing")
        text = self.read(ENTRY)
        lines = text.splitlines()
        if len(lines) > MAX_LINES:
            self.add(ENTRY, f"{len(lines)} lines, the limit is {MAX_LINES}")
        for line in lines:
            if "Planned" in line:
                continue
            first = ITEM.match(line)
            for token in CODE.findall(line):
                # `lib/` alone can be a name inside another folder, unless its line is about it
                top = first and token == first.group(1) and token.endswith("/")
                if not is_path(token) and not (top and PLAIN.fullmatch(token)):
                    continue
                if token.rstrip("/") in (MAP, LOCAL_MAP):
                    continue  # the map is optional
                if not (
                    self.has(token) or self.ends_with(token) or self.is_ignored(token)
                ):
                    self.add(ENTRY, f"names `{token}`, which does not exist", token)

    def parts(self, name, text, wanted):
        have = sections(text)
        for part in wanted:
            if not have.get(part):
                self.add(name, f"no text under `## {part}`")
        return have

    def contexts(self):
        entry = self.read(ENTRY) if ENTRY in self.files else None
        for name in sorted(self.files):
            folder, _, file = name.rpartition("/")
            # One at the root is the word list of another tool: AGENTS.md is our entry file
            if file != "CONTEXT.md" or not folder or SAMPLES & set(folder.split("/")):
                continue
            have = self.parts(name, self.read(name), CONTEXT_PARTS)
            for line in have.get("Inputs", "").splitlines():
                if "this run" in line or "Planned" in line:
                    continue
                for token in CODE.findall(line):
                    if not PLAIN.fullmatch(token) or not (
                        "/" in token or SUFFIX.search(token)
                    ):
                        continue
                    bases = ("", folder)
                    if not any(
                        self.has(token, b) or self.is_ignored(token, b) for b in bases
                    ):
                        self.add(name, f"input `{token}` does not exist", token)
            if entry is not None and not names(entry, name, index=False):
                self.add(name, f"not named in {ENTRY}")

    def numbered_code(self):
        for name in sorted(self.files):
            parts = name.split("/")
            if parts[-1] != "__init__.py":
                continue
            for n, part in enumerate(parts[:-1], 1):
                if part[:1].isdigit():
                    why = "a Python import cannot start with a number"
                    self.add("/".join(parts[:n]) + "/", why)

    def private(self):
        text = self.read(CONFIG) if CONFIG in self.files else ""
        if DATA_CHECK in text and "output/" not in text:
            why = "private data, but the commit check does not block `output/`"
            self.add(CONFIG, why)

    def card(self, name):
        text = self.read(name)
        self.parts(name, text, CARD_PARTS)
        about = []
        for line in text.splitlines():
            head = line.startswith("Files:")
            first = ITEM.match(line)
            for path, inside in CITED.findall(line):
                item = first and path == first.group(1)
                if not (head or item or is_path(path)):
                    continue
                if not self.has(path):
                    self.add(name, f"`{path}` does not exist", path)
                    continue
                if head:
                    about.append(path)
                source = self.read(path) if path in self.files else ""
                for word in CODE.findall(inside):
                    if word not in source:
                        self.add(name, f"`{word}` is not in `{path}`", word)
        if not about and not any(x.startswith("Files:") for x in text.splitlines()):
            self.add(name, "no `Files:` line")
        elif late := self.newer(name, about):
            why = f"{', '.join(late)} changed after this card: read the card again"
            self.add(name, why, hard=False)

    def map(self):
        index = f"{self.folder}/README.md"
        cards = sorted(
            name
            for name in self.files
            if name.startswith(self.folder + "/")
            and name.endswith(".md")
            and name != index
        )
        if index not in self.files:
            if cards:
                self.add(index, "missing, but there are cards")
        else:
            links = LINK.findall(self.read(index))
            for link in links:
                if not self.has(link, self.folder):
                    self.add(index, f"links `{link}`, which does not exist", link)
            linked = {
                posixpath.normpath(posixpath.join(self.folder, link)) for link in links
            }
            for name in cards:
                if name not in linked:
                    self.add(name, f"not linked in {index}")
        for name in cards:
            self.card(name)

    def exceptions(self):
        if EXCEPTIONS_FILE not in self.files:
            return {}
        text = sections(self.read(EXCEPTIONS_FILE)).get(EXCEPTIONS, "")
        return dict(m.groups() for m in map(EXCEPTION.match, text.splitlines()) if m)

    def check(self):
        """(the open faults and hints, {name: reason} of the faults that the owner accepted)."""
        self.entry()
        self.contexts()
        self.numbered_code()
        self.private()
        self.map()
        reasons = self.exceptions()
        used = {f.key: reasons[f.key] for f in self.faults if f.key in reasons}
        return [f for f in self.faults if f.key not in reasons], used
