# >>> ci-local engine: the same in every repo. Change only the lines above this one >>>
# It starts all checks at the same time and prints one line for each, with its seconds.
# `repo_setup.py ci` compares this part with claude/templates/ci/engine.sh of the dotfiles.
set -uo pipefail

# A Git hook exports GIT_DIR and more. A test that calls git would then change this repo, not its own
# shellcheck disable=SC2046 # one variable name in each word
unset $(git rev-parse --local-env-vars 2>/dev/null)
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P) || exit 1
# Started in a linked worktree of the same repo: check that worktree
common() { git -C "$1" rev-parse --path-format=absolute --git-common-dir 2>/dev/null; }
shared=$(common "$root")
[[ -n $shared && $(common .) == "$shared" ]] && root=$(git rev-parse --show-toplevel)
cd -- "$root" || exit 1

[[ ${#CHECKS[@]} -gt 0 ]] || { echo "ci-local: the list CHECKS in $0 is empty: add the lint and test commands of this repo" >&2; exit 1; }

# The checks read the files on the disk, and a push sends a commit
if [[ -z ${CI:-} ]]; then
  changed=$(git status --porcelain 2>/dev/null)
  # At a commit, the staged files are what the commit gets
  [[ -n ${PRE_COMMIT:-} && -z ${PRE_COMMIT_TO_REF:-} ]] && changed=$(grep -v '^[^ ?] ' <<<"$changed")
  [[ -z $changed ]] || echo "ci-local: warning: the result includes files that are not committed: $(head -3 <<<"$changed" | cut -c4- | paste -sd ' ' -)" >&2
  head=$(git rev-parse -q --verify HEAD 2>/dev/null)
  [[ -z ${PRE_COMMIT_TO_REF:-} || $PRE_COMMIT_TO_REF == "$head" ]] || echo "ci-local: warning: the push sends ${PRE_COMMIT_TO_REF:0:9}, but the checks read ${head:0:9}, the checkout" >&2
fi
# A check that starts its own repo, for example a test, must not read the commit of this push.
# By name: PRE_COMMIT_HOME is a setting of the user and stays
unset PRE_COMMIT PRE_COMMIT_{FROM_REF,TO_REF,SOURCE,ORIGIN,LOCAL_BRANCH,REMOTE_BRANCH,REMOTE_NAME,REMOTE_URL}
# A repo can define before_checks above, for example to compare tool versions
if declare -F before_checks >/dev/null; then before_checks; fi

# A template: macOS mktemp without one ignores TMPDIR and writes to /var/folders
logs=$(mktemp -d "${TMPDIR:-/tmp}/ci-local.XXXXXX") || { echo "ci-local: cannot make a temp file in ${TMPDIR:-/tmp}" >&2; exit 1; }
pids=()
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
trap 'rm -rf "$logs"' EXIT
trap 'stop_checks; exit 129' HUP
trap 'stop_checks; exit 130' INT
trap 'stop_checks; exit 143' TERM

total=$SECONDS
# Job control gives each check its own process group. Such a group must not read the terminal: it would stop.
set -m
for i in "${!CHECKS[@]}"; do
  # bash -c: a failure anywhere in an && chain fails the step (set -e would miss it)
  (
    start=$SECONDS
    bash -c "${CHECKS[i]}" >"$logs/$i.log" 2>&1
    status=$?
    echo $((SECONDS - start)) >"$logs/$i.seconds"
    exit "$status"
  ) </dev/null &
  pids[i]=$!
done
set +m

failed=()
for i in "${!CHECKS[@]}"; do
  printf '%-60.60s ' "${CHECKS[i]}"
  if wait "${pids[i]}"; then result=ok; else result=FAILED; failed+=("$i"); fi
  echo "$result $(cat "$logs/$i.seconds")s"
done
for i in ${failed[@]+"${failed[@]}"}; do
  cat "$logs/$i.log"
  echo "ci-local: \"${CHECKS[i]}\" failed. Fix it, then push again." >&2
done
[[ ${#failed[@]} -eq 0 ]] || exit 1
echo "ci-local: all ${#CHECKS[@]} checks passed in $((SECONDS - total))s"
