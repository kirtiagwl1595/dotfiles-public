#!/bin/sh
# Keeps main and master from moving inside Claude Code, whoever starts git: a script, an alias,
# `git $verb`. `install.py --only protect-main` names this file as a hook (Git 2.54 and later);
# the hooks of a repo still run next to it.
# Usage: protect-main.sh <reference-transaction|pre-push> [hook args]
#
# Only exit 3 refuses: the config command passes each other result, so that a broken copy of
# this file cannot stop every ref update on the computer (decision D45).

[ -n "${CLAUDECODE-}" ] || exit 0
event=${1-}
[ $# -gt 0 ] && shift
case $event in
  reference-transaction) [ "${1-}" = prepared ] || exit 0 ;; # the only state that can abort
  pre-push) ;;
  *) exit 0 ;;
esac

REFUSE=3
nl='
'

# Sets $branch for a main or master name in any letter case: on the default macOS and Windows
# volumes refs/heads/MAIN is the same file as refs/heads/main.
protected() {
  case $1 in
    [Mm][Aa][Ii][Nn]) branch=main ;;
    [Mm][Aa][Ss][Tt][Ee][Rr]) branch=master ;;
    *) return 1 ;;
  esac
}

# Read every line before any answer, and start no program: a fetch can bring 1,000 refs
lines=
tracking=
while IFS= read -r line; do
  if [ "$event" = pre-push ]; then
    # <local ref> <local oid> <remote ref> <remote oid>; a local ref such as
    # main@{1 day ago} holds spaces, so the fields are taken from the end
    rest=${line% *}
    ref=${rest##* }
  else
    ref=${line##* } # <old> <new> <ref>
  fi
  case $ref in
    refs/heads/*) protected "${ref#refs/heads/}" && lines=$lines$line$nl ;;
    refs/remotes/origin/*) tracking=$tracking$line$nl ;;
  esac
done
[ -n "$lines" ] || exit 0

# This runs in any repo, also one that the agent built: fetch nothing (in a partial clone
# the repo names the program for that) and believe no replace ref or graft.
export GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL=none GIT_NO_REPLACE_OBJECTS=1 GIT_GRAFT_FILE=/dev/null
g() { git -c core.fsmonitor=false -c core.hooksPath=/dev/null -c core.commitGraph=false "$@"; }

[ "$(g config --type=bool --get claude.allowMain 2>/dev/null)" = true ] && exit 0

# Test suites commit on main in temp folders. The list is fixed: a session can set TMPDIR.
# Only the sh of Git for Windows knows `pwd -W`, the Windows form of a path. Its /tmp is a
# mount that follows TMP, which a session can set too, so there the Windows form counts.
in_temp() {
  [ "${PROTECT_MAIN_IN_TEMP-}" != 1 ] || return 1
  real=$(CDPATH='' cd -P -- "$1" 2>/dev/null && { pwd -W 2>/dev/null || pwd -P; }) || return 1
  case $real/ in
    /tmp/* | /private/tmp/* | /var/folders/* | /private/var/folders/*) return 0 ;;
    [A-Za-z]:/[Uu]sers/*/AppData/Local/Temp/* | /[A-Za-z]/[Uu]sers/*/AppData/Local/Temp/*)
      rest=${real#*/[Uu]sers/}
      rest=${rest#*/} # one folder for the user name, so no deeper AppData counts
      case $rest/ in AppData/Local/Temp/*) return 0 ;; esac
      ;;
  esac
  return 1
}

# $1 = what was tried, $2 = more lines for this case
refuse() {
  {
    echo "protect-main: refused: $1. In Claude Code main changes only through a PR."
    [ -z "${2-}" ] || printf '%s\n' "$2"
    echo "Work on a branch: git switch -c feature/<name> (staged changes come along)."
    echo "The branch did not move, but the files may have changed: look at git status first."
    echo "Only the user allows main in a repo: git config claude.allowMain true"
  } >&2
  exit $REFUSE
}

set -f # the loops below split on spaces and must expand no name
IFS=$nl

if [ "$event" = pre-push ]; then
  # The remote decides, not this repo: a clone in /tmp can push to a real server
  url=${2-}
  windows=
  pwd -W >/dev/null 2>&1 && windows=1
  case $url in
    file://*)
      url=${url#file://}
      if [ -n "$windows" ]; then
        case $url in /[A-Za-z]:*) url=${url#/} ;; esac # file:///C:/x
      fi
      ;;
    *://*) url= ;;
    [A-Za-z]:[/\\]*) [ -n "$windows" ] || url= ;; # a drive on Windows, else host:path
    *) case ${url%%/*} in *:*) url= ;; esac ;;    # host:path
  esac
  [ -n "$url" ] && in_temp "$url" && exit 0
  for line in $lines; do
    remote_oid=${line##* }
    rest=${line% *}
    ref=${rest##* }
    rest=${rest% *}
    local_oid=${rest##* }
    case $remote_oid in *[!0]*) ;; *) continue ;; esac # the remote branch is new
    [ "$local_oid" = "$remote_oid" ] && continue
    refuse "push to $ref"
  done
  exit 0
fi

common=$(g rev-parse --git-common-dir 2>/dev/null) || exit 0
common=$(CDPATH='' cd -- "$common" 2>/dev/null && pwd -P) || exit 0
in_temp "$common" && exit 0

for line in $lines; do
  IFS=' '
  # shellcheck disable=SC2086 # three fields without spaces
  set -- $line
  old=$1 new=$2 ref=$3
  protected "${ref#refs/heads/}"
  # The old value of the line says nothing: branch -f and update-ref send zeros for a
  # branch that exists. No branch now means a first commit, a clone or a new branch.
  current=$(g show-ref --verify --hash "refs/heads/$branch" 2>/dev/null) || continue
  [ "$new" = "$current" ] && continue

  case $new in
    *[!0]*) ;;
    *) # a delete
      # pack-refs and gc remove the loose file after they wrote the same value to packed-refs
      [ "$old" = "$current" ] && grep -qxF "$old $ref" "$common/packed-refs" 2>/dev/null && continue
      hint=
      # In a rename Git (files backend) puts the reflog of the source branch in this file
      # before it asks here, and does not put it back. The next rename overwrites it
      log=$common/logs/refs/.tmp-renamed-log
      if [ -f "$log" ] && [ -f "$common/logs/$ref" ]; then
        # A rename onto main: Git has already deleted the source branch
        tip=$(tail -n 1 "$log" | cut -d' ' -f2)
        hint="If Git removed the branch that you renamed, restore it: git branch <name> $tip"
      elif [ -f "$log" ]; then
        hint="Git moved the reflog of $branch away. Put it back before the next rename:
mv \"$log\" \"$common/logs/$ref\""
      fi
      refuse "delete or rename of $branch" "$hint"
      ;;
  esac

  # A new value that origin already holds is a merged PR (git pull --ff-only). The same
  # batch can move origin/<branch> (git fetch origin main:main).
  known=$(g show-ref --verify --hash "refs/remotes/origin/$branch" 2>/dev/null)
  IFS=$nl
  for other in $tracking; do
    case $other in
      *" refs/remotes/origin/$branch")
        other=${other#* }
        known=$known$nl${other%% *}
        ;;
    esac
  done
  for have in $known; do
    g merge-base --is-ancestor "$new" "$have" 2>/dev/null && continue 2
  done
  refuse "change of $branch"
done
exit 0
