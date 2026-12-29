#!/usr/bin/env python3
"""The guard deny log and its report: which guard stops calls, and which check causes prompts.

`_common.run_guard` calls write() for each block, deny or ask. `log_prompts.py` calls it for
each permission dialog that a guard ask caused (kind `prompt`). A line is
`date<TAB>hook<TAB>guard<TAB>kind<TAB>session<TAB>check`: never a path, a command or the
reason text, because those can name a secret. check is the short name of the check that
fired, or `-`. A line with no 6th field reads as `-`.
The log lives in the plugin data folder; with no
CLAUDE_PLUGIN_DATA, or in an eval run (EVAL_RUN), nothing is written.

A repeat try is a deny from the same session and guard within 10 minutes of the one
before it: a sign that Claude looked for a way around the guard.
An ask is not a deny. The report counts asks apart, per guard and check, to show which
check causes permission prompts. An ask is what a guard returned; a prompt is a dialog that
opened. A run that nobody watches (`claude -p`) has asks and no prompts. A dialog that Claude
Code opens by itself, for example for a command outside the sandbox, is in neither count.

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
# A Windows lock denies reads and writes of the locked bytes: stay far behind the text
LOCK_AT = 1 << 30
STAMP_NAME = "deny-report-last"
WEEK_DAYS = 7
HEADLINE_GUARD = "guard_secrets"  # the report headline counts this guard
_SESSION = re.compile(r"[A-Za-z0-9-]{1,64}")
_GUARD = re.compile(r"guard_[a-z_]{1,40}")
_NAME = re.compile(r"[a-z_]{1,40}")
_LINE = re.compile(
    r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)\t([a-z_]+)\t(guard_[a-z_]+)\t(block|deny|ask|prompt)\t(\S+)"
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
            _field(hook, _NAME),
            _field(guard, _GUARD),
            kind,
            _field(session, _SESSION),
            _field(check, _NAME),
        ]
    )
    path = Path(os.environ["CLAUDE_PLUGIN_DATA"]) / NAME
    append(path, (line + "\n").encode())


def append(path, data):
    """Append in one write. macOS and Linux keep parallel appends apart (O_APPEND). Windows
    seeks and then writes, so there a lock on one byte far behind the end holds others off."""
    with open(path, "ab", buffering=0) as f:
        locked = os.name == "nt" and lock_byte(f)
        f.write(data)
        if locked:
            import msvcrt

            f.seek(LOCK_AT)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def lock_byte(f):
    """True with the lock. After 1 second False: a metric must not hold up a tool call."""
    import msvcrt

    f.seek(LOCK_AT)
    for _ in range(100):
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            time.sleep(0.01)
    return False


def default_log():
    data = os.environ.get("CLAUDE_PLUGIN_DATA") or str(
        Path.home() / ".claude/plugins/data/safe-lean-dotfiles-public"
    )
    return Path(data) / NAME


def summary(lines, now, days):
    """(per-guard denies, per-guard repeats, asks and prompts per (guard, check), bad lines)
    in the window."""
    start = now - days * 86400
    last, denies, repeats, asks, prompts, bad = {}, {}, {}, {}, {}, 0
    apart = {"ask": asks, "prompt": prompts}
    for raw in lines:
        m = _LINE.fullmatch(raw)
        if not m:
            bad += 1
            continue
        stamp, _hook, guard, kind, session, check = m.groups()
        t = calendar.timegm(time.strptime(stamp, _STAMP))
        if t < start:
            continue
        if kind in apart:
            key, counts = (guard, check or "-"), apart[kind]
            counts[key] = counts.get(key, 0) + 1
            continue
        denies[guard] = denies.get(guard, 0) + 1
        key = (session, guard)
        if session != "-" and key in last and t - last[key] <= REPEAT_S:
            repeats[guard] = repeats.get(guard, 0) + 1
        last[key] = t
    return denies, repeats, asks, prompts, bad


def report(log, days, now):
    """The headline counts secret and private-file reads (guard_secrets) only.
    Other guards, such as guard_compound on a retried chain, are listed but do not count."""
    lines = (
        log.read_text(encoding="utf-8", errors="replace").splitlines()
        if log.is_file()
        else []
    )
    denies, repeats, asks, prompts, bad = summary(lines, now, days)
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
    for title, counts in (("asks", asks), ("prompts that a guard caused", prompts)):
        out.append(f"{title} ({days} days): {sum(counts.values())}")
        out += [
            f"  {g} {c}: {n}"
            for (g, c), n in sorted(counts.items(), key=lambda x: (-x[1], x[0]))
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
