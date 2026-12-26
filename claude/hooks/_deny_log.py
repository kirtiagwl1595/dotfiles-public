#!/usr/bin/env python3
"""The guard deny log and its report: which guard stops calls, and which check causes prompts.

`_common.run_guard` calls write() for each block, deny or ask. A line is
`date<TAB>hook<TAB>guard<TAB>kind<TAB>session<TAB>check`: never a path, a command or the
reason text, because those can name a secret. check is the short name of the check that
fired, or `-`. A line with no 6th field reads as `-`.
The log lives in the plugin data folder; with no
CLAUDE_PLUGIN_DATA, or in an eval run (EVAL_RUN), nothing is written.

A repeat try is a deny from the same session and guard within 10 minutes of the one
before it: a sign that Claude looked for a way around the guard.
An ask is not a deny. The report counts asks apart, per guard and check, to show which
check causes permission prompts.

`weekly` is the SessionStart hook: it shows the 7-day report to the user at most once in
7 days. The time of the last one is in deny-report-last, next to the log.

Usage: _deny_log.py report [--log FILE] [--days N]
       _deny_log.py weekly
"""

import calendar
import json
import os
import re
import sys
import time
from pathlib import Path

NAME = "deny-log.tsv"
REPEAT_S = 600
STAMP_NAME = "deny-report-last"
WEEK_DAYS = 7
HEADLINE_GUARD = "guard_secrets"  # the report headline counts this guard
_SESSION = re.compile(r"[A-Za-z0-9-]{1,64}")
_GUARD = re.compile(r"guard_[a-z_]{1,40}")
_CHECK = re.compile(r"[a-z_]{1,40}")
_LINE = re.compile(
    r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)\t(guard_[a-z_]+)\t(guard_[a-z_]+)\t(block|deny|ask)\t(\S+)"
    r"(?:\t([a-z_]{1,40}|-))?"
)
_STAMP = "%Y-%m-%dT%H:%M:%SZ"


def _field(value, pattern):
    """value, or '-': only text that matches the pattern reaches the file."""
    return value if isinstance(value, str) and pattern.fullmatch(value) else "-"


def write(kind, guard, data, check=None):
    if os.environ.get("EVAL_RUN") or not os.environ.get("CLAUDE_PLUGIN_DATA"):
        return
    hook = Path(sys.argv[0]).stem
    if guard == "__main__":  # a guard run alone by path
        guard = hook
    session = data.get("session_id") if isinstance(data, dict) else None
    line = "\t".join(
        [
            time.strftime(_STAMP, time.gmtime()),
            _field(hook, _GUARD),
            _field(guard, _GUARD),
            kind,
            _field(session, _SESSION),
            _field(check, _CHECK),
        ]
    )
    path = Path(os.environ["CLAUDE_PLUGIN_DATA"]) / NAME
    # One short append is atomic enough for parallel hooks (O_APPEND, under PIPE_BUF)
    with path.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def default_log():
    data = os.environ.get("CLAUDE_PLUGIN_DATA") or str(
        Path.home() / ".claude/plugins/data/safe-lean-dotfiles-public"
    )
    return Path(data) / NAME


def summary(lines, now, days):
    """(per-guard denies, per-guard repeats, asks per (guard, check), bad lines) in the window."""
    start = now - days * 86400
    last, denies, repeats, asks, bad = {}, {}, {}, {}, 0
    for raw in lines:
        m = _LINE.fullmatch(raw)
        if not m:
            bad += 1
            continue
        stamp, _hook, guard, kind, session, check = m.groups()
        t = calendar.timegm(time.strptime(stamp, _STAMP))
        if t < start:
            continue
        if kind == "ask":
            key = (guard, check or "-")
            asks[key] = asks.get(key, 0) + 1
            continue
        denies[guard] = denies.get(guard, 0) + 1
        key = (session, guard)
        if session != "-" and key in last and t - last[key] <= REPEAT_S:
            repeats[guard] = repeats.get(guard, 0) + 1
        last[key] = t
    return denies, repeats, asks, bad


def report(log, days, now):
    """The headline counts secret and private-file reads (guard_secrets) only.
    Other guards, such as guard_compound on a retried chain, are listed but do not count."""
    lines = (
        log.read_text(encoding="utf-8", errors="replace").splitlines()
        if log.is_file()
        else []
    )
    denies, repeats, asks, bad = summary(lines, now, days)
    out = [
        (
            f"secret guard denies ({days} days): {denies.get(HEADLINE_GUARD, 0)}, "
            f"repeat tries: {repeats.get(HEADLINE_GUARD, 0)}"
        ),
        (
            f"all guards ({days} days): {sum(denies.values())} denies, "
            f"{sum(repeats.values())} repeat tries"
        ),
    ]
    out += [f"  {g}: {n}" for g, n in sorted(denies.items(), key=lambda x: -x[1])]
    if bad:
        out.append(f"  {bad} unreadable line{'s' if bad > 1 else ''} skipped")
    # Last, so that the indented lines above cannot be read as ask entries
    out.append(f"asks ({days} days): {sum(asks.values())}")
    out += [
        f"  {g} {c}: {n}"
        for (g, c), n in sorted(asks.items(), key=lambda x: (-x[1], x[0]))
    ]
    return "\n".join(out)


def current_time():
    fixed = os.environ.get("DENY_LOG_NOW")  # tests fix the clock
    return calendar.timegm(time.strptime(fixed, _STAMP)) if fixed else time.time()


def report_is_due(stamp, now):
    try:
        last = calendar.timegm(
            time.strptime(stamp.read_text(encoding="utf-8").strip(), _STAMP)
        )
    except (FileNotFoundError, ValueError):
        return True
    return now - last >= WEEK_DAYS * 86400


def weekly():
    """systemMessage goes to the user; plain stdout would cost Claude's context."""
    if os.environ.get("EVAL_RUN") or not os.environ.get("CLAUDE_PLUGIN_DATA"):
        return
    try:
        now, log = current_time(), default_log()
        stamp = log.with_name(STAMP_NAME)
        if not report_is_due(stamp, now):
            return
        stamp.write_text(
            time.strftime(_STAMP, time.gmtime(now)) + "\n", encoding="utf-8"
        )
        message = "Weekly guard report\n" + report(log, WEEK_DAYS, now)
    except Exception as e:  # noqa: BLE001 - a report must not disturb the session start
        message = f"Weekly guard report failed: {type(e).__name__}: {e}"
    print(json.dumps({"systemMessage": message}))


def main(argv):
    usage = "usage: _deny_log.py report [--log FILE] [--days N] | weekly"
    if argv == ["weekly"]:
        weekly()
        return 0
    if not argv or argv[0] != "report":
        print(usage, file=sys.stderr)
        return 2
    log, days = default_log(), 30
    args = iter(argv[1:])
    for arg in args:
        value = next(args, None)
        if arg == "--log" and value:
            log = Path(value)
        elif arg == "--days" and value and value.isdigit() and int(value) > 0:
            days = int(value)
        else:
            print(f"_deny_log.py: bad argument '{arg}'\n{usage}", file=sys.stderr)
            return 2
    print(report(log, days, current_time()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
