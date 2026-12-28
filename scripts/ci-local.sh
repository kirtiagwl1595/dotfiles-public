#!/usr/bin/env bash
# Runs the checks of .github/workflows/test.yml on this computer, all at the same time, before you push.
# tests/test_scripts.py keeps the first list equal to the one-line run steps of test.yml.
# The second list runs only when its tool is installed (no CI step, extra safety).
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

CHECKS=(
  "git ls-files --eol claude/hooks/py.sh | grep -q \"i/lf.*w/lf\""
  "uvx ruff@0.17.2 check . && uvx ruff@0.17.2 format --check ."
  "uv run --no-project --with pytest --with pytest-xdist pytest -q -rs --durations=15 -n auto --dist worksteal tests"
  "uv run --no-project python install.py --check"
  "bash install.sh --check"
)
# "tool|command": skipped when the tool is missing
OPTIONAL=(
  "shellcheck|shellcheck -S warning install.sh scripts/*.sh claude/*.sh claude/hooks/*.sh"
  "zsh|zsh -n shell/zsh/.zshrc shell/zsh/.zprofile"
)

ruff_pin_check() {  # warn only: a different ruff can format differently from CI
  local pin have
  pin=$(sed -n 's/.*uvx ruff@\([0-9.]*\) .*/\1/p' .github/workflows/test.yml | head -1)
  have=$(ruff --version 2>/dev/null | awk '{print $2}')
  [[ -z $pin || $have == "$pin" ]] || echo "ci-local: ruff ${have:-missing} here, ruff@$pin in test.yml: the checks above use uvx ruff@$pin" >&2
}

# A template: macOS mktemp without one ignores TMPDIR and writes to /var/folders
logs=$(mktemp -d "${TMPDIR:-/tmp}/ci-local.XXXXXX") || { echo "ci-local: cannot make a temp file in ${TMPDIR:-/tmp}" >&2; exit 1; }
failed=()
stop_checks() {
  local groups group n sig alive
  groups=$(jobs -p)  # each check has its own process group, so no tool of a check stays behind
  # Again until a group is empty: a program that starts while the signal goes out misses it.
  # After 3 seconds KILL, for a check that ignores TERM
  for ((n = 0; n < 60; n++)); do
    sig=TERM alive=
    ((n < 30)) || sig=KILL
    for group in $groups; do kill "-$sig" -- "-$group" 2>/dev/null && alive=1; done
    [[ -n $alive ]] || break
    sleep 0.1
  done
  wait
}
trap '[[ ${#failed[@]} -gt 0 ]] || rm -rf "$logs"' EXIT  # the log of a failed check stays
trap 'stop_checks; exit 129' HUP
trap 'stop_checks; exit 130' INT
trap 'stop_checks; exit 143' TERM
ruff_pin_check

run=("${CHECKS[@]}")
for entry in ${OPTIONAL[@]+"${OPTIONAL[@]}"}; do
  command -v "${entry%%|*}" >/dev/null 2>&1 && run+=("${entry#*|}")
done

pids=()
# Job control gives each check its own process group. Such a group must not read the terminal: it would stop.
set -m
for i in "${!run[@]}"; do
  # bash -c: a failure anywhere in an && chain fails the step (set -e would miss it)
  bash -c "${run[i]}" >"$logs/$i.log" 2>&1 </dev/null &
  pids[i]=$!
done
set +m

for i in "${!run[@]}"; do
  printf '%-60.60s ' "${run[i]}"
  if wait "${pids[i]}"; then echo ok; else echo FAILED; failed+=("$i"); fi
done
# A skipped test counts as a pass in pytest: say it, or the missing private-term check goes unseen
if grep -q 'SKIPPED.*private terms file' "$logs"/*.log; then
  echo "ci-local: test_no_private_term was SKIPPED (no readable private terms file): this run did NOT check for private terms"
fi
for i in ${failed[@]+"${failed[@]}"}; do
  cat "$logs/$i.log"
  echo "ci-local: \"${run[i]}\" failed (log: $logs/$i.log). Fix it, then push again." >&2
done
[[ ${#failed[@]} -eq 0 ]] || exit 1
echo "ci-local: all checks passed"
