#!/usr/bin/env python3
"""PermissionRequest Bash|PowerShell: count the permission dialogs that a guard ask caused.

The deny log has one `ask` line for each ask that a guard returned, also in a run that
nobody watches. Claude Code starts this hook when a dialog is about to open. It runs the
same checks on the same command, and writes an ask that they return as a `prompt` line.
The payload has no tool_use_id, so a second look at the command is the only link.

It never decides: no output, and always exit 0. A failure is one line on stderr, with the
type of the error only: its text can hold a part of the command.
"""

import contextlib
import io
import json
import sys


def count(data):
    # guard_bash prints "Blocked" and exits 2 when a guard cannot load. Nothing is blocked here
    with contextlib.redirect_stderr(io.StringIO()):
        import _deny_log
        from _common import decide
        from guard_bash import CHECKS
    result, guard = decide(CHECKS, data)
    if result and result[0] == "ask":
        _deny_log.write("prompt", guard, data, *result[2:3])


def main():
    session = None
    try:
        # Bytes, not text: on Windows the text layer decodes as cp1252
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        session = data.get("session_id")
        count(data)
    except (Exception, SystemExit) as e:  # noqa: BLE001 - a crash must not decide the call
        cause = e.__context__ if isinstance(e, SystemExit) and e.__context__ else e
        module = cause.name if isinstance(cause, ImportError) else None
        why = " ".join(filter(None, [type(cause).__name__, module]))
        print(
            f"log_prompts: dialog not counted, session {session}: {why}",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
