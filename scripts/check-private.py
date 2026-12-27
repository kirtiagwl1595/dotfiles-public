#!/usr/bin/env python3
"""Look for private text in each commit that a push would publish.

tests/test_public_content.py reads only the files as they are now. A push publishes each commit,
so a name that one commit adds and the next one removes is public too. This script reads the
message, the author and committer, the file names and the added lines of each commit in a range,
and optionally the text of a PR.

  python3 scripts/check-private.py                     commits that origin/main does not have
  python3 scripts/check-private.py --base REF          commits that REF does not have
  python3 scripts/check-private.py --text pr-body.md   the same, plus this file (repeat it for more)

It looks for the terms of your private list (~/.config/claude/private-terms.txt), your git name and
email, any other email address and any home path. In the author and committer, your own email and
the noreply addresses of GitHub pass: you chose to sign with them. It prints where a hit is, never
the text itself.

Exit codes: 0 = nothing found. 1 = something found. 2 = the check did not run: no readable terms,
or git failed. Run it outside the sandbox if the sandbox hides the list. Python 3.9+, no packages.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "claude" / "hooks"))
from guard_private_terms import TERMS, found, load_terms

# A domain ends in letters: not ruff@0.17.2
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-zA-Z]{2,}\b")
HOME_PATH = re.compile(r"(?:/Users|/home|[A-Za-z]:\\Users)[/\\](\w{2,})", re.IGNORECASE)
PLACEHOLDER_USERS = {
    "x",
    "runner",
    "runneradmin",
    "me",
    "you",
    "user",
    "name",
    "linuxbrew",
}


class CheckFailed(Exception):
    """The check could not run, so it says nothing about the commits."""


def emails(text):
    """Email addresses that are not made up. git@host is an SSH remote, not a mail address."""
    return [
        m
        for m in EMAIL.findall(text)
        # The sample in the unslop-ui skill, and the committer of a merge on github.com
        if m not in ("name@company.com", "noreply@github.com")
        and not m.endswith(("@t", "@y", "@example.com"))
        and not m.startswith("git@")
    ]


def home_paths(text):
    return [
        m.group(0)
        for m in HOME_PATH.finditer(text)
        if m.group(1).lower() not in PLACEHOLDER_USERS
    ]


def git(repo, *args, codes=(0,)):
    p = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, check=False
    )
    if p.returncode not in codes:
        why = p.stderr.decode("utf-8", "replace").strip()
        raise CheckFailed(f"git {' '.join(args[:3])} failed: {why}")
    return p.stdout.decode("utf-8", "replace")


def private_words(repo):
    """(what it is, the text) for each term. The first part is safe to print."""
    blocked, renames = load_terms()
    terms = blocked + [old for old, _ in renames]
    if not terms:
        raise CheckFailed(f"no term in {TERMS}, or no permission to read it")
    words = [(f"term {i} of the private list", t) for i, t in enumerate(terms, 1)]
    for key in ("user.name", "user.email"):
        value = git(repo, "config", "--get", key, codes=(0, 1)).strip()
        parts = {value, *(w for w in value.split() if len(w) > 3)} if value else ()
        words += [(f"git {key}", p) for p in sorted(parts)]
    return words


def hits(text, words):
    out = [label for label, word in words if found(word, text)]
    out += ["an email address"] * bool(emails(text))
    out += ["a home path"] * bool(home_paths(text))
    return out


def added_lines(patch):
    """(file, line number, text) of each added line of a patch with no context lines."""
    path, number, in_hunk = "?", 0, False
    for line in patch.split("\n"):
        if line.startswith("diff --git "):
            in_hunk = False
        elif line.startswith("@@ "):
            in_hunk = True
            number = int(re.search(r"\+(\d+)", line).group(1))
        elif not in_hunk and line.startswith("+++ "):
            path = line[4:].rstrip("\t").removeprefix("b/")
        elif in_hunk and line.startswith("+"):
            yield path, number, line[1:]
            number += 1


def identity_hits(repo, sha, words):
    """(role, what) of each hit in the names and emails that git writes in a commit."""
    own = git(repo, "config", "--get", "user.email", codes=(0, 1)).strip().lower()
    terms = [(label, word) for label, word in words if not label.startswith("git ")]
    for role, code in (("author", "a"), ("committer", "c")):
        form = f"--format=%{code}n%n%{code}e"
        name, email = git(
            repo, "show", "-s", "--no-show-signature", form, sha
        ).splitlines()[:2]
        fine = email.lower() == own or email.endswith("@users.noreply.github.com")
        for what in hits(f"{name}\n{email}", terms):
            if not (fine and what == "an email address"):
                yield role, what


def scan_commit(repo, sha, words):
    """(place, what) of each hit in one commit."""
    short = sha[:9]
    for role, what in identity_hits(repo, sha, words):
        yield f"{short} {role}", what
    for what in hits(
        git(repo, "show", "-s", "--no-show-signature", "--format=%B", sha), words
    ):
        yield f"{short} message", what
    # A merge is compared with its first parent: that is what it adds to the branch
    diff = (
        "--format=",
        "--no-show-signature",
        "--no-renames",
        "--diff-merges=first-parent",
        "--no-color",
    )
    names = git(repo, "show", *diff, "--name-only", "-z", sha).split("\0")
    for i, name in enumerate(filter(None, names), 1):
        for what in hits(name, words):
            yield (
                f"{short} name of file {i}",
                what,
            )  # the name itself is the private text
    patch = git(
        repo, "-c", "core.quotePath=false", "show", *diff, "--no-ext-diff", "--no-textconv",
        "--text", "--unified=0", "--src-prefix=a/", "--dst-prefix=b/", sha,
    )  # fmt: skip
    for path, number, text in added_lines(patch):
        for what in hits(text, words):
            shown = "a file with a private name" if hits(path, words) else path
            yield f"{short} {shown}:{number}", what


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--base", default="origin/main", help="default: origin/main")
    ap.add_argument("--text", action="append", default=[], metavar="FILE")
    ap.add_argument("--repo", default=".", help="default: the current folder")
    args = ap.parse_args(argv)
    try:
        words = private_words(args.repo)
        shas = git(args.repo, "rev-list", "--reverse", f"{args.base}..HEAD").split()
        result = [hit for sha in shas for hit in scan_commit(args.repo, sha, words)]
        for name in args.text:
            lines = Path(name).read_text(encoding="utf-8").splitlines()
            for number, line in enumerate(lines, 1):
                result += [(f"{name}:{number}", what) for what in hits(line, words)]
    except (CheckFailed, OSError, UnicodeDecodeError) as e:
        print(f"check-private: the check did NOT run: {e}", file=sys.stderr)
        return 2
    for place, what in result:
        print(f"{place}: {what}")
    print(
        f"check-private: {len(shas)} commit(s) and {len(args.text)} text file(s) read, "
        f"{len(result)} hit(s)",
        file=sys.stderr,
    )
    return 1 if result else 0


if __name__ == "__main__":
    sys.exit(main())
