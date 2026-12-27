# shellcheck shell=bash
# Sourced by the shell hooks: `pyrun` runs a working Python 3.9+, on macOS, Linux and Windows
# (Git Bash), where `python3` can be the Microsoft Store stub. Returns 127 when there is none;
# the shell hooks then do nothing, because they only advise (the guards fail closed in py.sh).
export PYTHONUTF8=1
pyrun() {
  local p
  for p in python3 "py -3" python; do
    # $p unquoted on purpose: "py -3" is a program and an option
    if $p -I -c "import sys; sys.exit(sys.version_info < (3, 9))" >/dev/null 2>&1; then
      # Windows Python ends a printed line with CRLF; bash `read` keeps the \r in the last field
      # (so `== True` fails). Strip it here, once, and keep Python's own exit status.
      # -I: the current folder is the project, and a json.py there must not be imported by
      # `-c`. -I also drops PYTHONUTF8, hence -X utf8.
      # LC_ALL=C: in a UTF-8 locale the macOS tr stops at an invalid byte and cuts the output.
      $p -I -X utf8 "$@" | LC_ALL=C tr -d '\r'
      local status=("${PIPESTATUS[@]}")
      ((status[0])) && return "${status[0]}"
      return "${status[1]}"
    fi
  done
  return 127
}

# Call before the first git command in a folder: from then on, its repo config runs no command
# (see _git.py). If the helper fails it returns 1, and the hook must run no git there.
# The values name the drivers of that one repo, so use safe_cd to go to another folder.
safe_git() {
  local git_env
  git_env=$(pyrun -B "$(dirname "${BASH_SOURCE[0]}")/_git.py" env "$1" 2>/dev/null) || return 1
  eval "$git_env"
  # Git Bash rewrites a value that looks like a path when it starts git.exe. The key of a
  # filter named `a:/b` would then name another filter. No effect on macOS and Linux.
  export MSYS2_ENV_CONV_EXCL="GIT_CONFIG_KEY_${MSYS2_ENV_CONV_EXCL:+;$MSYS2_ENV_CONV_EXCL}"
}

# cd, with the safe values of that folder. The values of the folder before stay on too.
safe_cd() {
  [[ $1 -ef $PWD ]] || { cd "$1" 2>/dev/null && safe_git "$PWD"; }
}

# One path form for every comparison and key: forward slashes, as `git rev-parse` prints them
# on Windows (a C:\x path from a test or an env var becomes C:/x)
fwd() { printf '%s' "${1//\\//}"; }

# A hash of stdin, with the tool this machine has (shasum is not on every Git Bash)
sha() {
  if command -v shasum >/dev/null 2>&1; then shasum; else sha1sum; fi
}
