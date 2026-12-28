#!/usr/bin/env python3
"""PreToolUse Bash: check each part of a compound command against the ask/deny rules.

Permission rules match only the start of the command text, so a step after `cd x &&`
or in the `git -C <dir>` form gets past them. This hook splits the command (quotes,
heredocs, `$(...)` and `bash -c` aware) and matches every part on its own.

- Any part matches a deny rule: deny. Any part matches an ask rule: ask.
- Outside the sandbox (dangerouslyDisableSandbox), a compound command may hold only
  allowed parts (and `cd`); else deny and tell Claude to split it, so each risky
  part gets its own prompt. `bash -c`, `eval`, `xargs` and `find -exec` hide a command,
  so outside the sandbox they always deny. A pipe stage that only filters stdin is not
  a step: `glab auth status | head -8` is one command.
- A curl or wget stage piped into a shell, or `bash <(curl x)`: deny, in and outside the
  sandbox.
- curl or wget in the text with a code runner word in a compound command: ask. A coarse
  check; the sandbox and network allowlist are the real control.
- A forced branch delete and a git command that skips the Git hooks: ask, in each spelling
  that git accepts. A settings rule matches text, so it misses some and hits searches.
- A `gh` or `glab` filter that reads the environment, or that the shell builds: deny. The
  same for a `jq` or `awk` stage in a command with `gh`.
- A protection of main switched off (`-c hook.*`, `git config` of a hook or of
  claude.allowMain, CLAUDECODE unset or emptied): deny. No prompt: the user runs it.
- `env -S "<command>"`: deny. `env` splits that text with rules of its own, so no guard
  reads it.
- A command it cannot parse: deny, because the other guards cannot read it either; Claude
  writes it in a simpler form. From the PowerShell tool: ask, as the parser knows only
  POSIX quoting and valid PowerShell can fail it.
"""

import fnmatch
import itertools
import json
import os
import re
import shlex
from collections import namedtuple
from pathlib import Path

from _common import run_guard

SEPARATORS = set(";&|\n()")
SHELLS = {"bash", "sh", "zsh"}
CARRIERS = SHELLS | {"eval", "xargs"}
# PowerShell names its download commands and `iex` too
FETCHERS = {"curl", "wget", "iwr", "irm", "invoke-webrequest", "invoke-restmethod"}
EXPRESSION_RUNNERS = {"iex", "invoke-expression"}
SOURCES = {"source", "."}
INLINE = {"python": "-c", "python3": "-c", "py": "-c", "node": "-e", "osascript": "-e"}
POWERSHELLS = {"powershell", "pwsh"}
# A backslash before a path character is a Windows path separator, not a shell escape:
# `\x` and `/x` are both plain text to bash, so the rewrite never moves a word boundary
PATH_BACKSLASH = re.compile(r"\\(?=[\w.~-])")
# Programs that start the program named after them, with the options that take the next word
WRAPPERS = {
    "command": (),
    "nohup": (),
    "time": (),
    "setsid": (),
    "sudo": ("-u", "-g"),
    "env": ("-u", "--unset", "-C", "--chdir", "-P", "-S", "-a", "--argv0"),
    "exec": ("-a",),
    "nice": ("-n", "--adjustment"),
    "timeout": ("-s", "--signal", "-k", "--kill-after"),
    "gtimeout": ("-s", "--signal", "-k", "--kill-after"),
    "stdbuf": ("-i", "-o", "-e"),
    "ionice": ("-c", "-n", "-p", "-P", "-u"),
    "caffeinate": ("-t", "-w"),
}
# Words between the options of a wrapper and its program: the duration of timeout
WRAPPER_OPERANDS = {"timeout": 1, "gtimeout": 1}
# Wrappers that an allow rule reads through outside the sandbox. After any other one, a step
# of a compound command there counts as not allowed
PLAIN_WRAPPERS = {"sudo", "command", "env", "nohup", "time"}
# Shell words that can stand in front of a command: `do git push` runs git push
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "coproc"}
KEYWORDS |= {"function"}
XARGS_VALUE_OPTS = {"-I", "-J", "-L", "-P", "-R", "-S", "-E", "-n", "-s"}
FIND_EXEC = {"-exec", "-execdir", "-ok", "-okdir"}
# git global options whose value is the next word (the `--opt=value` form is one word)
GIT_VALUE_OPTS = {
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--config-env",
    "--attr-source",
    "--super-prefix",
}
HEREDOC = re.compile(
    r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)(?:\n[ \t]*\2[ \t]*(?=\n|$)|\Z)", re.DOTALL
)
REDIRECT = re.compile(r"[<>]+&?")
SUBST = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
SED_PRINT = re.compile(r"(\d+|\$)(,(\d+|\$))?p")
AWK_UNSAFE = re.compile(r"system|getline|ARGV|ARGC|ENVIRON|[|>]")
# How a jq filter reads the environment. Not a field, a variable or a string of that name
JQ_ENV = r"\$ENV\b|(?<![\w.$\"])env\b"
JQ_UNSAFE = re.compile(rf"import|include|{JQ_ENV}")
AWK_ENV = r"\bENVIRON\b"
# jq options that take the words after them, with their number
JQ_VALUED = {"--arg": 2, "--argjson": 2, "--slurpfile": 2, "--rawfile": 2}
JQ_VALUED |= {"--argfile": 2, "--indent": 1, "-L": 1}
# The filter option of gh and glab: `--jq x`, `--jq=x`, `-q x`, `-qx`, or at the end of
# a group of short flags. `-t` is also a title, so it counts only with --json or `gh api`
FORGE_FILTER_OPT = re.compile(r"--jq(=|$)|-[A-Za-z]*?q")
FORGE_TEMPLATE_OPT = re.compile(r"--template(=|$)|-[A-Za-z]*?t")


def _any(_words, _operands):
    return True


# Stdin filter: option flags it may take, those that take a value, the allowed counts
# of words before any file, and a check on the words (a script must not run code)
FILTERS = {
    "head": ("cnq", "cn", {0}, _any),
    "tail": ("cnqr", "cn", {0}, _any),
    "cat": ("n", "", {0}, _any),
    "wc": ("clmw", "", {0}, _any),
    "grep": ("EFcinovw", "ABC", {1}, _any),
    "sort": ("fnru", "kt", {0}, _any),
    "uniq": ("cdiu", "", {0}, _any),
    "jq": ("cerS", "", {1}, lambda _w, ops: not JQ_UNSAFE.search(ops[0])),
    "tr": ("cds", "", {1, 2}, _any),
    "cut": ("s", "cdf", {0}, _any),
    "column": ("t", "s", {0}, _any),
    "sed": (
        "n",
        "",
        {1},
        lambda w, ops: "-n" in w and bool(SED_PRINT.fullmatch(ops[0])),
    ),
    "awk": ("", "F", {1}, lambda _w, ops: not AWK_UNSAFE.search(ops[0])),
}
# git commands that run hooks and take --no-verify; the short commit flags with a value
HOOK_RUNNERS = {"commit", "merge", "push", "pull", "rebase", "am"}
COMMIT_VALUED = "mFCct"
# Tools that start another program by name, and the programs with ask rules they can start
STARTERS = {"uv", "uvx", "pipx"}
HUB_CLIS = {"hf", "huggingface-cli"}
# Coarse words, on raw text. Edges keep `curl.sh` and `x/python/y` from matching
FETCH_WORD = re.compile(
    r"(?<![\w.-])(curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)(?![\w./-])",
    re.IGNORECASE,
)
RUNNER_WORD = re.compile(
    r"(?<![\w.-])(bash|sh|zsh|dash|ksh|fish|eval|source|python[\d.]*|py|node|ruby|perl"
    r"|php|osascript|xargs|iex|invoke-expression|powershell|pwsh|cmd)(?![\w./-])"
    r"|\$SHELL|\$\{SHELL\}",
    re.IGNORECASE,
)
QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
PROCESS_SUBST = re.compile(r"[<=]\(")
# What the shell keeps together in a word: a quoted text or a character after a backslash
KEPT = r"""'[^']*'|"(?:\\.|[^"\\])*"|\\."""
# A comment or a continued line, or a whole word: a `#` inside a word starts no comment
COMMENT_OR_WORD = re.compile(
    rf"""(#[^\n]*|\\\n)|(?:{KEPT}|[^\s;&|()<>'"\\])+""", re.DOTALL
)
KEPT_TEXT = re.compile(KEPT, re.DOTALL)
KEPT_OR_EXPANDED = re.compile(rf"{KEPT}|[$`]", re.DOTALL)
SHELL_TEXT = "SHELL_TEXT_"  # stands for a `$` or a backtick that the shell expands


def plain_lines(cmd):
    """The command without comments, and with each continued line joined to the next."""

    def joined(kept):
        return "" if kept[0] == "\\\n" else kept[0]

    return COMMENT_OR_WORD.sub(
        lambda m: "" if m[1] else KEPT_TEXT.sub(joined, m[0]), cmd
    )


def lexer(cmd):
    """Shell words and separators; a newline is a separator, not white space."""
    lex = shlex.shlex(plain_lines(cmd), posix=True, punctuation_chars=";&|<>()\n")
    # shlex drops the newline with a comment, and sees a comment inside a word
    lex.commenters = ""
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    return lex


def filters_stdin(words):
    """True for a pipe stage that reads only stdin and writes only stdout. An allowlist:
    an option or a word it does not know makes the stage a real step."""
    if not words or words[0] not in FILTERS:
        return False
    flags, valued, counts, safe = FILTERS[words[0]]
    operands, i = [], 1
    while i < len(words):
        w = words[i]
        i += 1
        if w == "-" or not w.startswith("-"):
            operands.append(w)
        elif w.startswith("--") or not (
            w[1:].isdigit() or w[1] in valued or set(w[1:]) <= set(flags)
        ):
            return False
        elif w[1] in valued:
            i += len(w) == 2  # the value is the next word
    return len(operands) in counts and safe(words, operands)


def pipe_filters(cmd):
    """The top-level stages after a plain `|` that only filter stdin."""
    found, cur, sep, redirected = [], [], None, False

    def close():
        if sep == "|" and not redirected and filters_stdin(cur):
            found.append(list(cur))

    for tok in lexer(HEREDOC.sub("\n", cmd)):
        if tok and set(tok) <= SEPARATORS:
            close()
            cur, sep, redirected = [], tok, False
        elif REDIRECT.fullmatch(tok):
            redirected = True
        else:
            cur.append(tok)
    close()
    return found


def pipelines(cmd):
    """Each pipeline as its stages, in data-flow order. `bash <(curl x)` counts as
    `curl x | bash`. Parentheses do not end a stage, so `(curl x) | bash` stays one pipeline."""
    lines, line, cur = [], [], []

    def close_stage():
        nonlocal cur
        words = command_words(cur)
        if "<(" in words:
            cut = words.index("<(")
            line.extend([words[cut + 1 :], words[:cut]])
        elif words:
            line.append(words)
        cur = []

    for tok in lexer(cmd):
        if not tok or not set(tok) <= SEPARATORS:
            cur.append(tok)
            continue
        sep = tok.replace("(", "").replace(")", "")
        if not sep:
            continue
        close_stage()
        if sep.strip("\n") not in ("|", "|&"):
            lines.append(line)
            line = []
    close_stage()
    return [*lines, line]


def runs_download(cmd):
    """True when a curl or wget stage feeds a later stage that runs its input as code."""
    for line in pipelines(cmd):
        norms = [normalize(stage) for stage in line]
        first = next(
            (i for i, n in enumerate(norms) if n[:1] and n[0] in FETCHERS), None
        )
        if first is not None and any(
            reads_stdin(n) or n[:1] and n[0] in SOURCES for n in norms[first + 1 :]
        ):
            return True
    return False


def may_run_download(cmd, parts):
    """Coarse check on the raw text, quotes left in place: a download and a code runner
    in more than one command, or `<(` or `=(` outside quotes. It sees text, not data flow, so it asks; it does not deny."""
    if not FETCH_WORD.search(cmd):
        return False
    if PROCESS_SUBST.search(QUOTED.sub("", cmd)):
        return True
    words = words_of(cmd)
    # `. file` runs a file too, and a lone dot is no word to search the text for
    runner = RUNNER_WORD.search(cmd) or any(w[0] == "." for w in words)
    return bool(runner) and max(len(parts), len(words)) > 1


def settings_files(cwd):
    """The plugin baseline and its sandbox rules, then the user and project settings."""
    return [
        Path(__file__).resolve().parents[1] / "settings.base.json",
        Path(__file__).resolve().parents[1] / "settings.sandbox.json",
        Path.home() / ".claude" / "settings.json",
        Path(cwd) / ".claude" / "settings.json",
        Path(cwd) / ".claude" / "settings.local.json",
    ]


def load_rules(cwd):
    """{allow, ask, deny: [rule text]} from the settings files."""
    rules = {"allow": [], "ask": [], "deny": []}
    for f in settings_files(cwd):
        try:
            perms = json.loads(f.read_text(encoding="utf-8")).get("permissions", {})
        except (OSError, ValueError, AttributeError):
            continue
        for kind in rules:
            rules[kind] += [
                r[5:-1]
                for r in perms.get(kind, [])
                if r.startswith("Bash(") and r.endswith(")")
            ]
    return rules


def matches(rule, text):
    if rule.endswith(":*"):
        prefix = rule[:-2]
        return text == prefix or text.startswith(prefix + " ")
    if "*" in rule:
        return fnmatch.fnmatchcase(text, rule.replace("[", "[[]"))
    return text == rule


def command_words(words):
    """A redirect (>, >>, 2>&1, <) ends the command words; the rest are file names."""
    cut = next((i for i, w in enumerate(words) if REDIRECT.fullmatch(w)), len(words))
    if 0 < cut < len(words) and words[cut - 1].isdigit():
        cut -= 1  # the 2 in 2>&1
    return words[:cut]


def words_of(cmd, scopes=False):
    """Split into parts (lists of words). Raises ValueError on an unclosed quote.
    `scopes`: also give each parenthesis as a part of its own, ["("] or [")"]."""
    parts, cur = [], []
    for tok in lexer(cmd):
        if tok and set(tok) <= SEPARATORS:
            parts.append(command_words(cur))
            cur = []
        elif scopes and set(tok) & set("()") and set(tok) <= SEPARATORS | set("<>="):
            # `<(` and `)>` also open and close a subshell; a redirect goes on after it
            parts.append(command_words(cur))
            rest = tok[max(tok.rfind("("), tok.rfind(")")) + 1 :]
            cur = [rest] if rest else []
        else:
            cur.append(tok)
            continue
        if scopes:
            parts += [[c] for c in tok if c in "()"]
    parts.append(command_words(cur))
    return [words for words in parts if words]


def program(word):
    """The program a word names: no folder, lower case, no .exe (`C:/Git/bin/GIT.EXE` → git).
    Windows finds programs in any case; matching too much is the safe side."""
    name = os.path.basename(word.replace("\\", "/")).lower()
    return name.removesuffix(".exe")


def short_options(word, valued):
    """`-iuNAME` as ["-i", "-u", "NAME"]: short options share a word, and the value of a
    `valued` one can be attached. Any other word stays as it is."""
    if not re.match(r"-[^-]", word):
        return [word]
    found = []
    for at, letter in enumerate(word[1:], 2):
        found.append("-" + letter)
        if found[-1] in valued:
            return found + ([word[at:]] if word[at:] else [])
    return found


def splits_text(word):
    """True for the option of `env` that takes a whole command as text: -S, also in a group
    or with its value attached, and each short form of --split-string."""
    name = word.partition("=")[0]
    long = len(name) > 2 and "--split-string".startswith(name)
    return long or "-S" in short_options(word, WRAPPERS["env"])


def program_at(words):
    """The index of the program: after VAR=value, shell keywords and wrappers like sudo.
    `env -S` is the program itself: the text after it names the one that runs."""
    i = 0
    while i < len(words):
        if re.match(r"^\w+=", words[i]):
            i += 1  # its value can end in the name of a wrapper
            continue
        name = program(words[i])
        if name not in WRAPPERS and words[i] not in KEYWORDS:
            break
        start = i
        i += 2 if name == "function" else 1  # its name follows
        valued = WRAPPERS.get(name, ())
        while i < len(words) and words[i].startswith("-"):
            if name == "env" and splits_text(words[i]):
                return start
            i += 2 if short_options(words[i], valued)[-1] in valued else 1
        i += WRAPPER_OPERANDS.get(name, 0)
    return i


def env_words(words):
    """[(wrapper or None, word)] in front of the program, with the short options of each
    wrapper split."""
    found, wrapper = [], None
    for w in words[: program_at(words)]:
        if program(w) in WRAPPERS and "=" not in w:
            wrapper = program(w)
            found.append((wrapper, w))
        else:
            split = short_options(w, WRAPPERS[wrapper]) if wrapper else [w]
            found += [(wrapper, part) for part in split]
    return found


def normalize(words):
    """Drop VAR=value, shell keywords, wrappers like sudo (and their options), a path, case
    and .exe on the program, and git global options."""
    w = list(words[program_at(words) :])
    if w:
        w[0] = program(w[0])
    if w and w[0] == "git":
        w = ["git", *w[git_options(w)[0] :]]
    return w


def git_options(words):
    """For words that start with git: (index of the subcommand, the -C folders in order)."""
    i, folders = 1, []
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "-C" and i + 1 < len(words):
            folders.append(words[i + 1])
        i += 2 if words[i] in GIT_VALUE_OPTS else 1
    return i, folders


def reads_stdin(norm):
    """True for a shell with no -c and no script file: it runs what comes on stdin.
    After -s, words are the arguments of the stdin script, not a script file.
    PowerShell `iex` runs its pipeline input."""
    if norm[:1] and norm[0] in EXPRESSION_RUNNERS:
        return True
    if not norm or norm[0] not in SHELLS or "-c" in norm:
        return False
    return "-s" in norm or all(w.startswith("-") for w in norm[1:])


def _switch(word):
    """`/c`, `-Command` → `c`, `command`: cmd and PowerShell take both `/` and `-`."""
    # Git Bash writes `cmd //c`: a single slash would be turned into a path
    return word.lstrip("-/").lower() if word[:1] in "-/" and len(word) > 1 else None


def carried(norm):
    """The command text that `cmd /c` or `powershell -Command` runs, else None."""
    if norm[0] == "cmd":
        keys = ("c", "k", "r")
    elif norm[0] in POWERSHELLS:
        keys = ("c", "co", "com", "comm", "comma", "comman", "command")
    else:
        return None
    i = next((i for i, w in enumerate(norm) if i and _switch(w) in keys), None)
    return None if i is None else " ".join(norm[i + 1 :])


def encoded(norm):
    """True for `powershell -EncodedCommand`: base64 text that no guard can read."""
    return norm[0] in POWERSHELLS and any(
        (s := _switch(w)) and (s == "ec" or "encodedcommand".startswith(s))
        for w in norm[1:]
    )


def windows_paths(cmd):
    return PATH_BACKSLASH.sub("/", cmd)


def inner_commands(norm):
    """The commands that xargs and find run, so the rules see them in the sandbox too."""
    if norm[0] == "xargs":
        i, mark = 1, None
        while i < len(norm) and norm[i].startswith("-"):
            flag = norm[i]
            if flag in ("-I", "-J"):
                mark = "".join(norm[i + 1 : i + 2])
            elif flag[:2] in ("-I", "-J"):
                mark = flag[2:]
            elif flag[:2] == "-i":
                mark = flag[2:] or "{}"
            elif flag.startswith("--replace"):
                mark = flag.partition("=")[2] or "{}"
            i += 2 if flag in XARGS_VALUE_OPTS else 1
        words = norm[i:]
        found = [words]
        if mark:
            # The placeholder holds what comes on stdin: a variable that no guard knows
            place = re.compile(rf"(?<![\w-]){re.escape(mark)}(?![\w-])")
            unknown = [place.sub("$__placeholder", w) for w in words]
            # Also as written: `xargs -I git git push` can still run git
            found += [unknown] if unknown != words else []
        return found if words else []
    if norm[0] != "find":
        return []
    found = [["rm"]] if "-delete" in norm else []
    for i, w in enumerate(norm):
        if w in FIND_EXEC:
            found.append(
                list(itertools.takewhile(lambda x: x not in (";", "+"), norm[i + 1 :]))
            )
    return [c for c in found if c]


def parts_of(cmd, depth=0, texts=None, scopes=False):
    """Every part to check, as (raw words, normalized words), including hidden commands.
    `texts` collects each command text, also those hidden in `bash -c` and `$(...)`.
    `scopes`: the parts of each subshell stand between ( and ) parts (see words_of)."""
    found = []
    texts = [] if texts is None else texts
    cmd = windows_paths(cmd)

    def inner(text):
        """The parts of a command that runs in a shell of its own."""
        parts = parts_of(text, depth + 1, texts, scopes)
        if not scopes:
            return parts
        return [(["("], ["("]), *parts, ([")"], [")"])]

    for m in HEREDOC.finditer(cmd):
        # The body is code only when a shell reads it; for cat, git commit etc. it is text
        line = cmd[cmd.rfind("\n", 0, m.start()) + 1 : m.start()]
        try:
            heads = words_of(line)
        except ValueError:
            continue
        if depth < 3 and heads and reads_stdin(normalize(heads[-1])):
            found += inner(m.group(3))
    cmd = HEREDOC.sub("\n", cmd)
    texts.append(cmd)
    for m in SUBST.finditer(cmd):
        found += inner(m.group(1) or m.group(2) or "")
    for words in words_of(cmd, scopes):
        # A keyword alone on its line stays a part: it opens a block
        norm = normalize(words) or [w for w in words[:1] if w in KEYWORDS]
        if not norm:
            continue  # only VAR=value: nothing runs
        found.append((words, norm))
        found += [(c, n) for c in inner_commands(norm) if (n := normalize(c))]
        if depth < 3 and norm and norm[0] in SHELLS and "-c" in norm[:-1]:
            found += inner(norm[norm.index("-c") + 1])
        elif depth < 3 and norm and norm[0] == "eval":  # eval runs in this shell
            found += parts_of(" ".join(norm[1:]), depth + 1, texts, scopes)
        elif depth < 3 and (text := carried(norm)) is not None:
            found += inner(text)
    return found


def hidden(norm):
    """True for a part that runs a command given as text: bash -c, a shell reading stdin,
    python -c, eval, xargs, find -exec, cmd /c, powershell -Command."""
    return bool(norm) and (
        (norm[0] in SHELLS and "-c" in norm)
        or carried(norm) is not None
        or encoded(norm)
        or reads_stdin(norm)
        or INLINE.get(norm[0]) in norm
        or norm[0] in CARRIERS - SHELLS
        or (norm[0] == "find" and ("-exec" in norm or "-delete" in norm))
    )


def skips_hooks(raw, norm):
    """True for a git command that does not run the Git hooks: --no-verify, its short form
    -n (commit and am), or `git -c core.hooksPath=...`."""
    if any(
        raw[i] == "-c" and raw[i + 1].lower().startswith("core.hookspath=")
        for i in range(len(raw) - 1)
    ):
        return True
    if norm[:1] != ["git"] or len(norm) < 2 or norm[1] not in HOOK_RUNNERS:
        return False
    valued = COMMIT_VALUED if norm[1] == "commit" else ""
    short, long = git_flags(norm[2:], valued)
    return ("n" in short and norm[1] in ("commit", "am")) or has_long(
        long, "--no-verify", 7
    )


# What switches off a protection of main. A short list of literal forms, not a boundary:
# GIT_CONFIG_*, HOME and `env -i` pass
CONFIG_VERBS = {
    *("get", "set", "unset", "list", "edit", "rename-section", "remove-section"),
}
CONFIG_VALUED = ("-f", "--file", "--blob", "--type", "--default", "--comment")
# The PowerShell and cmd forms. Names there have no case
PS_EMPTIED = re.compile(r"\$\{?env:claudecode\}?\s*=\s*(\$null)?\s*", re.IGNORECASE)
PS_ITEM = re.compile(r"env:[/\\]*claudecode", re.IGNORECASE)
PS_REMOVERS = {"remove-item", "ri", "rm", "del", "erase", "rd", "rmdir", "clear-item"}
PS_REMOVERS |= {"cli", "clear-content"}
PS_SETTERS = {"set-item", "si"}


def main_rule_key(key):
    """True for a config key that switches the protection of main on or off."""
    key = key.lower()
    return key.startswith("hook.") or key.partition("=")[0] == "claude.allowmain"


def overrides_hooks(raw, norm):
    """True for `git -c <key>=` or `git --config-env=<key>=` with a key of main_rule_key()."""
    if norm[:1] != ["git"]:
        return False
    words = raw[program_at(raw) :]
    # After the git command, -c is another option
    options = words[: git_options(words)[0]]
    return any(
        (w in ("-c", "--config-env") and main_rule_key("".join(options[i + 1 : i + 2])))
        or (w.startswith("--config-env=") and main_rule_key(w.partition("=")[2]))
        for i, w in enumerate(options)
    )


def writes_hook_config(norm):
    """True for `git config` that changes a hook or claude.allowMain."""
    if norm[:2] != ["git", "config"]:
        return False
    flags = {w for w in norm[2:] if w.startswith("-")}
    words = [
        w
        for before, w in zip(norm[1:], norm[2:])
        if not w.startswith("-") and before not in CONFIG_VALUED
    ]
    verb = words.pop(0) if words[:1] and words[0] in CONFIG_VERBS else None
    name = words[0].lower() if words else ""
    section = {"--remove-section", "--rename-section"} & flags
    if section or verb in ("remove-section", "rename-section"):
        return name.split(".")[0] == "hook"
    if verb in ("get", "list") or any(f.startswith(("--get", "--list")) for f in flags):
        return False
    writes = (
        verb in ("set", "unset")
        or len(words) > 1
        or {"--add", "--replace-all", "--unset", "--unset-all"} & flags
    )
    return bool(writes) and main_rule_key(name)


def drops_in_windows(words, norm):
    """The PowerShell and cmd ways to unset or empty CLAUDECODE."""
    if PS_EMPTIED.fullmatch(" ".join(words[program_at(words) :])):
        return True
    head = norm[0] if norm else ""
    if head == "set":  # cmd: `set NAME=` removes the variable
        return len(norm) == 2 and norm[1].upper() == "CLAUDECODE="
    named = any(PS_ITEM.fullmatch(part) for w in norm[1:] for part in w.split(","))
    emptied = head in PS_SETTERS and norm[-1].lower() in ("", "$null")
    return named and (head in PS_REMOVERS or emptied)


def drops_claudecode(words, norm):
    """True when CLAUDECODE is unset or emptied: the Git hook acts only when it is set.
    A new `claude` sets it again."""
    before = env_words(words)
    head = norm[0] if norm else ""
    if head == "claude":
        return False
    if drops_in_windows(words, norm):
        return True
    if head == "unset":
        return "CLAUDECODE" in norm
    if head in ("export", "declare", "typeset"):
        off = (
            w for w in norm if re.match(r"-\w*n" if head == "export" else r"\+\w*x", w)
        )
        if "CLAUDECODE=" in norm or ("CLAUDECODE" in norm and any(off)):
            return True
    if any(w == "CLAUDECODE=" for _, w in before):
        return True
    words = [w for wrapper, w in before if wrapper == "env"]
    return "--unset=CLAUDECODE" in words or any(
        w in ("-u", "--unset") and words[i + 1 : i + 2] == ["CLAUDECODE"]
        for i, w in enumerate(words)
    )


def forced_delete(norm):
    """True for a branch delete that git does not refuse for unmerged work."""
    if norm[:2] != ["git", "branch"]:
        return False
    short, long = git_flags(norm[2:])
    delete = "d" in short or has_long(long, "--delete", 3)
    force = "f" in short or has_long(long, "--force", 6)
    return "D" in short or (delete and force)


def git_flags(words, valued=""):
    """(short flag letters, long flags) of a git command, without option values: in
    `commit -mn` the n is the message. `valued`: the short flags that take a value."""
    short, long, i = set(), [], 0
    while i < len(words) and words[i] != "--":
        w = words[i]
        i += 1
        if w.startswith("--"):
            long.append(w)
        elif w.startswith("-"):
            for at, letter in enumerate(w[1:], 2):
                short.add(letter)
                if letter in valued:
                    i += at == len(w)  # nothing attached: the value is the next word
                    break
    return short, long


def has_long(flags, name, least):
    """True when a flag is `name` or a short form of it that git accepts (`--del`)."""
    return any(len(f) >= least and name.startswith(f) for f in flags)


def mark_expansions(cmd):
    """The command with SHELL_TEXT for each `$` and backtick that the shell expands: not
    in single quotes, where jq has its own `$x`, and not after a backslash."""

    def mark(m):
        if m[0].startswith("'"):
            return m[0]
        return re.sub(
            r"(\\.)|[$`]", lambda x: x[1] or SHELL_TEXT, m[0], flags=re.DOTALL
        )

    return KEPT_OR_EXPANDED.sub(mark, cmd)


def forge_filters(parts, templates=False):
    """The filters of the gh and glab commands: the text after the option, or the next word.
    `templates`: also the Go templates, which can print only what the shell puts in them."""
    for _, norm in parts:
        if norm[:1] not in (["gh"], ["glab"]):
            continue
        formats = templates and (
            norm[1:2] == ["api"] or any(w.startswith("--json") for w in norm)
        )
        for word, after in zip(norm, [*norm[1:], ""]):
            m = FORGE_FILTER_OPT.match(word) or (
                formats and FORGE_TEMPLATE_OPT.match(word)
            )
            if m:
                yield word[m.end() :].lstrip("=") or after


def jq_filter(norm):
    """The filter of a jq command: its first word that is no option and no option value."""
    i = 1
    while i < len(norm):
        word = norm[i]
        if word != "-" and word.startswith("-"):
            i += 1 + JQ_VALUED.get(word, 0)
        else:
            return word
    return ""


def calls_forge(parts):
    """True when a part runs gh or glab, also through forge.sh."""
    return any(
        norm[:1] in (["gh"], ["glab"])
        or any(os.path.basename(w) == "forge.sh" for w in norm)
        for _, norm in parts
    )


# What every check sees. texts: (raw text, normalized text, normalized words) per part
Command = namedtuple("Command", "cmd off parts texts download rules cwd sources")


def in_rules(rules, raw, text, loose=False):
    """Deny and ask rules also match in any case (`SUDO`, `Git Push`): more matches is the
    safe side. Allow rules stay exact, so case never widens what runs without a question."""
    return any(
        matches(r, raw)
        or matches(r, text)
        or (
            loose
            and (matches(r.lower(), raw.lower()) or matches(r.lower(), text.lower()))
        )
        for r in rules
    )


def first_rule_hit(c, kind):
    loose = kind != "allow"
    return next(
        (t for raw, t, _ in c.texts if in_rules(c.rules[kind], raw, t, loose)), None
    )


def denied_part(c):
    seg = first_rule_hit(c, "deny")
    return seg and f"Denied part: `{seg}`."


def hook_switched_off(c):
    # From the sources: a part that only assigns (`CLAUDECODE=;`) is not in `parts`.
    # Only with the word in the text: a second split of a long command takes time
    named = "claudecode" in c.cmd.lower()
    every = (words for text in c.sources if named for words in words_of(text))
    found = any(drops_claudecode(w, normalize(w)) for w in every) or any(
        overrides_hooks(raw, norm) or writes_hook_config(norm) for raw, norm in c.parts
    )
    return found and (
        "This switches off a protection of main: a Git hook, or the rule for main in a "
        "repo. Leave it as it is. If the user wants it, the user runs the command."
    )


def piped_download(c):
    return (
        c.download and "Do not pipe a download into a shell. Save it and read it first."
    )


def filter_reads_env(c):
    """`gh ... --jq env`. gh and glab leave the sandbox, which hides variables such as
    GH_TOKEN, and an allow rule lets their reads pass with no other check. A jq or awk
    stage in the same command can leave with them. Text that the shell builds is unknown
    (`--jq "$F"`), so it counts too."""
    if not calls_forge(c.parts):
        return None
    jq = [jq_filter(n) for _, n in c.parts if n[:1] == ["jq"]]
    awk = [" ".join(n[1:]) for _, n in c.parts if n[:1] in (["awk"], ["gawk"])]
    found = any(re.search(JQ_ENV, f) for f in [*forge_filters(c.parts), *jq]) or any(
        re.search(AWK_ENV, f) for f in awk
    )
    # Only with a `$` or a backtick in the text: a second split of a long command takes time
    expands = "$" in c.cmd or "`" in c.cmd
    if not found and expands and (jq or list(forge_filters(c.parts, templates=True))):
        try:
            marked = parts_of(mark_expansions(c.cmd))
            built = [*forge_filters(marked, templates=True)]
            built += [jq_filter(n) for _, n in marked if n[:1] == ["jq"]]
        except ValueError:
            built = [SHELL_TEXT]
        found = any(SHELL_TEXT in f for f in built)
    return found and (
        "This filter can print the environment variables, which can hold a token. Write "
        "it in single quotes, with no `env` and no shell variable or `$(...)`."
    )


def split_by_env(c):
    # program_at() gives env as the program only for this form
    return any(norm[0] == "env" for _, _, norm in c.texts) and (
        "`env -S` hides a command from the guards. Write the command itself, without -S."
    )


def carrier_outside(c):
    t = c.off and next((t for _, t, norm in c.texts if hidden(norm)), None)
    return t and f"Outside the sandbox, run the command directly, not through `{t}`."


def chain_outside(c):
    if not c.off:
        return None
    # A step behind a keyword is never allowed and never a plain cd: the keyword says
    # that the command is more than one step
    keyed = {
        raw
        for raw, _, _ in c.texts
        if (head := raw.split(" ", 1)[0]) in KEYWORDS
        or program(head) in WRAPPERS.keys() - PLAIN_WRAPPERS
    }
    steps = [x for x in c.texts if x[2][:1] != ["cd"] or x[0] in keyed]
    for stage in pipe_filters(c.cmd):
        # One stage removes one step: an equal part elsewhere still counts
        match = next((x for x in steps if x[0] == " ".join(stage)), None)
        if match:
            steps.remove(match)
    unallowed = (
        t
        for raw, t, _ in steps
        if raw in keyed or not in_rules(c.rules["allow"], raw, t)
    )
    t = len(steps) > 1 and next(unallowed, None)
    return t and f"Outside the sandbox, run one specific command. Split out `{t}`."


def coarse_download(c):
    try:
        risky = may_run_download(c.cmd, c.parts)
    except ValueError:
        risky = True  # a heredoc line can hold a quote that the split of parts drops
    return risky and "A download may run as code here. Ask first."


def part_warnings(raw, norm):
    if skips_hooks(raw, norm):
        yield "This command turns off git hooks."
    if encoded(norm):
        yield "PowerShell -EncodedCommand hides the command."


def untrusted_part(c):
    why = next((w for raw, norm in c.parts for w in part_warnings(raw, norm)), None)
    return why and f"{why} Ask first."


def forced_branch_delete(c):
    t = next((t for _, t, norm in c.texts if forced_delete(norm)), None)
    return t and f"`{t}` can drop commits that are not merged. Ask first."


def started_hub_cli(norm):
    """`hf upload x` for `uvx hf upload x`: a rule can match the start of the text."""
    if norm[0] not in STARTERS:
        return None
    for i, word in enumerate(norm):
        name = program(word.split("@")[0])  # uvx hf@latest
        if name in HUB_CLIS:
            return " ".join([name, *norm[i + 1 :]])
    return None


def asked_part(c):
    started = (started_hub_cli(norm) for _, _, norm in c.texts)
    seg = first_rule_hit(c, "ask") or next(
        (t for t in started if t and in_rules(c.rules["ask"], t, t)), None
    )
    return seg and f"This command holds `{seg}`, which needs permission. Ask first."


# Each check returns its reason, or a false value when it does not hit. The first reason
# decides. Every deny comes before every ask, so an ask never takes the place of a deny.
CHECKS = (
    ("deny", denied_part),
    ("deny", hook_switched_off),
    ("deny", piped_download),
    ("deny", filter_reads_env),
    ("deny", split_by_env),
    ("deny", carrier_outside),
    ("deny", chain_outside),
    ("ask", coarse_download),
    ("ask", untrusted_part),
    ("ask", forced_branch_delete),
    ("ask", asked_part),
)


def decide(tool_input, rules, cwd=".", tool="Bash"):
    """(kind, reason, check name) of the first check that hits, else None."""
    cmd = windows_paths(tool_input.get("command", ""))
    try:
        sources = []
        parts = parts_of(cmd, texts=sources)
        download = any(runs_download(text) for text in sources)
    except ValueError:
        if tool == "PowerShell":
            return "ask", "Cannot split this command safely. Ask first.", "unparsable"
        why = "Cannot split this command safely. Write it in a simpler form."
        return "deny", why, "unparsable"
    texts = [(" ".join(raw), " ".join(norm), norm) for raw, norm in parts]
    off = bool(tool_input.get("dangerouslyDisableSandbox"))
    c = Command(cmd, off, parts, texts, download, rules, cwd, sources)
    return next(
        ((kind, why, test.__name__) for kind, test in CHECKS if (why := test(c))), None
    )


def check(data):
    cwd = data.get("cwd") or os.getcwd()
    tool = data.get("tool_name", "")
    return decide(data.get("tool_input", {}), load_rules(cwd), cwd, tool)


if __name__ == "__main__":
    run_guard(check)
