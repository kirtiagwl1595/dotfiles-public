#!/usr/bin/env bash
# SessionStart (snapshot) + Stop: if Python files changed in a uv project with tests/, run pytest.
# Failures go back to Claude (exit 2) so it fixes them before finishing.
# Runs only when the .py changes differ from the session start or the last passing run.
# Skip repos you only read: CLAUDE_TEST_GATE_SKIP="/path/one:/path/two" (path prefixes).
# Off until you opt in: create ~/.config/claude/test-gate (an empty file is enough). Stop hooks
# run outside the sandbox, so the gate would run the repo's tests and uv downloads at each Stop.
# No set -e: a hook must exit 0 or 2, never 1.
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/_py.sh"
# A skill eval runs the plugin in a child session; its gates must not grade the skill.
# `claude plugin eval` passes on only EVAL_* variables.
[[ -n ${EVAL_RUN:-} ]] && exit 0
[[ -f ${CLAUDE_TEST_GATE:-$HOME/.config/claude/test-gate} ]] || exit 0
input=$(cat)
IFS=$'\x1f' read -r cwd sid active < <(pyrun -c '
import json, sys
d = json.loads(sys.argv[1])
print("\x1f".join(str(d.get(k) or "") for k in ("cwd", "session_id", "stop_hook_active")))
' "$input") || exit 0

cd "$cwd" 2>/dev/null || exit 0
own_count=${GIT_CONFIG_COUNT:-} # before safe_git adds its own values after these
safe_git "$PWD" || exit 0
root=$(git rev-parse --show-toplevel 2>/dev/null) || exit 0
# Other people's repos (read-only clones): their conftest would run outside the sandbox
# The list splits on ":" (or ";"), but a Windows drive "C:" keeps its colon
IFS=: read -ra skip_roots <<<"$(fwd "${CLAUDE_TEST_GATE_SKIP:-}" | tr ';' ':')"
n=${#skip_roots[@]}
for ((i = 0; i < n; i++)); do
  prefix=${skip_roots[i]}
  if [[ $prefix =~ ^[A-Za-z]$ && $((i + 1)) -lt $n ]]; then
    prefix="$prefix:${skip_roots[++i]}"
  fi
  [[ -n $prefix && $root == "${prefix%/}"/* ]] && exit 0
done
safe_cd "$root" || exit 0 # core.worktree can name a folder of another repo, with its own drivers
[[ -f pyproject.toml && -d tests ]] || exit 0
# No session id: no fingerprint, so every Stop with .py changes runs the tests
state=${sid:+${TMPDIR:-/tmp}/claude-tests-$sid}

fingerprint() { # the .py changes against HEAD, plus untracked .py contents
  local new
  new=$(git ls-files -o --exclude-standard -- '*.py')
  {
    git diff --no-ext-diff --no-textconv --submodule=short --ignore-submodules=dirty HEAD --binary -- '*.py'
    # One after the other: two writers in one pipe can change the order, and so the hash
    [[ -z $new ]] || { echo "$new" && git hash-object --stdin-paths <<<"$new"; }
  } 2>&1 | sha | cut -d' ' -f1
}

now=$(fingerprint)
if [[ ${1:-} == snapshot ]]; then
  [[ -n $state ]] && echo "$now" >"$state"
  exit 0
fi
# After a block: check again only when the .py files changed since the failure.
# The same tree (or no session id to compare with) lets Claude stop: no loop.
if [[ $active == True ]]; then
  [[ -n $state && -f $state.fail && "$(cat "$state.fail")" != "$now" ]] || exit 0
fi
[[ -n "$(git status --porcelain --ignore-submodules=dirty -- '*.py' 2>/dev/null)" ]] || exit 0
[[ -n $state && -f $state && "$(cat "$state")" == "$now" ]] && exit 0

# A repo's own .venv wins: its packages may be listed only in requirements.txt, which
# `uv run` ignores, and `uv run` writes a uv.lock into a repo that is not a uv project.
cmd=()
for venv_py in .venv/bin/python .venv/Scripts/python.exe; do
  if [[ -x $venv_py ]] && "$venv_py" -I -c 'import pytest' 2>/dev/null; then
    cmd=("$venv_py" -m pytest -q -x)
    break
  fi
done
if ((${#cmd[@]} == 0)); then
  UV=$(command -v uv || echo "$HOME/.local/bin/uv")
  [[ -x $UV ]] || exit 0
  cmd=("$UV" run --quiet --with pytest pytest -q -x)
fi
# The tests get the user's own git settings back: with the safe ones, a test that clones fails
run_tests() {
  unset GIT_NO_LAZY_FETCH GIT_ALLOW_PROTOCOL GIT_CONFIG_COUNT
  [[ -z $own_count ]] || export GIT_CONFIG_COUNT=$own_count
  "${cmd[@]}"
}
if ! out=$(run_tests 2>&1); then # $(...) is a subshell: the hook keeps the safe values
  [[ -n $state ]] && echo "$now" >"$state.fail"
  printf 'Tests failed. Fix them before finishing:\n%s\n' "$(tail -n 30 <<<"$out")" >&2
  exit 2
fi
[[ -n $state ]] && {
  echo "$now" >"$state"
  rm -f "$state.fail"
}
exit 0
