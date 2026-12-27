#!/usr/bin/env bash
# SessionStart (snapshot) + Stop (check): after real work, ask once for a lesson.
# Off until you opt in: create ~/.config/claude/lesson-gate (an empty file is enough).
# Real work = since the session started, the start root's content changed or got your own commits,
# or a worktree of the same repo has changes or your own commits: the one where the session now is,
# or one added since the start (the session can leave it before Stop).
# A tree that was already dirty at start does not count; .claude/lessons/ and .claude/worktrees/ are ignored.
. "$(dirname "${BASH_SOURCE[0]}")/_py.sh"
# A skill eval runs the plugin in a child session; its gates must not grade the skill.
# `claude plugin eval` passes on only EVAL_* variables.
[[ -n ${EVAL_RUN:-} ]] && exit 0
[[ -f ${CLAUDE_LESSON_GATE:-$HOME/.config/claude/lesson-gate} ]] || exit 0
input=$(cat)
# One Python start reads every field (\x1f keeps empty fields in place)
IFS=$'\x1f' read -r cwd sid active source < <(pyrun -c '
import json, sys
d = json.loads(sys.argv[1])
print("\x1f".join(str(d.get(k) or "") for k in ("cwd", "session_id", "stop_hook_active", "source")))
' "$input") || exit 0

[[ -n $sid ]] || exit 0 # no id: sessions would share one state file
cd "$cwd" 2>/dev/null || exit 0
safe_git "$PWD" || exit 0
root=$(git rev-parse --show-toplevel 2>/dev/null) || exit 0
safe_cd "$root" || exit 0 # core.worktree can name a folder of another repo, with its own drivers
# A worktree shares the main checkout's .git; lessons live there (removing a worktree deletes its ignored files)
common_dir() { git -C "$1" rev-parse --path-format=absolute --git-common-dir 2>/dev/null; }
common=$(common_dir .)
main=$root
[[ ${common##*/} == .git ]] && main=${common%/.git}
# A git-tracked home is not a project: Claude's own writes under ~ (.claude, caches) would look like real work.
[[ "$(pwd -P)" == "$(cd "$HOME" 2>/dev/null && pwd -P)" ]] && exit 0
state="${TMPDIR:-/tmp}/claude-lesson-$sid"
skip=(':(exclude).claude/lessons' ':(exclude).claude/worktrees')

fingerprint() { # hash of every change against HEAD, plus untracked file contents
  local base new
  base=$(git rev-parse --verify -q HEAD || git hash-object -t tree /dev/null)
  new=$(git ls-files -o --exclude-standard -- . "${skip[@]}")
  {
    git diff --no-ext-diff --no-textconv --submodule=short --ignore-submodules=dirty "$base" --binary -- . "${skip[@]}"
    # one git process hashes all untracked files; their names go in the hash too
    # (one after the other: two writers in one pipe can change the order, and so the hash)
    [[ -z $new ]] || { echo "$new" && git hash-object --stdin-paths <<<"$new"; }
  } 2>&1 | sha | cut -d' ' -f1
}

own_commits() { # 0 when HEAD has commits you authored, committed since the start
  # Author, not committer: a GitHub squash merge of your PR keeps you as author (the committer is then a GitHub no-reply address).
  # --since filters by commit time, so PRs merged before the session do not count.
  local range=HEAD filter=()
  [[ -n $head ]] && range="$head..HEAD"
  [[ -n $email ]] && filter=(--fixed-strings "--author=$email")
  [[ -n $start ]] && filter+=("--since=@$start")
  (($(git rev-list --count "${filter[@]}" "$range" 2>/dev/null || echo 0) > 0))
}

worktree_work() { # 0 when this worktree, which has no baseline, has any change or own commit
  [[ -n $(git status --porcelain --ignore-submodules=dirty -- . "${skip[@]}") ]] || own_commits
}

worktrees() { git -C "$1" worktree list --porcelain 2>/dev/null | sed -n 's/^worktree /worktree=/p'; }

case "$1" in
snapshot)
  # /compact starts the same session again: keep its baseline and its "asked" line
  [[ $source == compact && -f $state ]] && exit 0
  {
    fingerprint
    echo "root=$root"
    echo "head=$(git rev-parse --verify -q HEAD)"
    echo "start=$(date +%s)"
    worktrees "$root"
  } >"$state"
  ;;
check)
  [[ $active == True ]] && exit 0
  [[ -f "$state" ]] || exit 0
  snap=$(head -n1 "$state")
  start_root=$(sed -n 's/^root=//p' "$state")
  head=$(sed -n 's/^head=//p' "$state")
  start=$(sed -n 's/^start=//p' "$state")
  email=$(git config user.email)
  work=""
  if [[ -z $start_root ]]; then # state from an older version: compare in this root only
    [[ $snap != "$(fingerprint)" ]] && work=1
  else
    if cd "$start_root" 2>/dev/null; then
      safe_git "$PWD" || exit 0 # it can be another repo, with drivers of its own
      { [[ $snap != "$(fingerprint)" ]] || own_commits; } && work=1
      cd "$root" || exit 0
    fi
    start_common=$(common_dir "$start_root")
    # The worktree where the session now is
    if [[ -z $work && $root != "$start_root" && $start_common == "$common" ]]; then
      worktree_work && work=1
    fi
    # No list in the state (an older version wrote it): which worktrees are new is unknown
    if [[ -z $work ]] && grep -q '^worktree=' "$state"; then
      while IFS= read -r line; do
        # The path can hold a different repo by now
        [[ -n $start_common && $(common_dir "${line#worktree=}") == "$start_common" ]] || continue
        # A subshell: each worktree can have its own config, so it gets its own safe values
        (safe_cd "${line#worktree=}" && worktree_work) && {
          work=1
          break
        }
      done < <(worktrees "$start_root" | grep -vxFf <(grep '^worktree=' "$state"))
    fi
  fi
  [[ -n $work ]] || exit 0
  compgen -G "$main/.claude/lessons/$(date +%F)-*.md" >/dev/null && exit 0
  grep -qx asked "$state" && exit 0
  echo asked >>"$state"
  echo "Real work changed files in this repo: write the lesson to $main/.claude/lessons/$(date +%F)-<topic>.md before the final message." >&2
  exit 2
  ;;
esac
