# shellcheck shell=bash
# Sourced by the shell hooks: `pyrun` runs a working Python 3.9+, on macOS, Linux and Windows
# (Git Bash), where `python3` can be the Microsoft Store stub. Returns 127 when there is none;
# the shell hooks then do nothing, because they only advise (the guards fail closed in py.sh).
export PYTHONUTF8=1
pyrun() {
  local p
  for p in python3 "py -3" python; do
    # $p unquoted on purpose: "py -3" is a program and an option
    if $p -c "import sys; sys.exit(sys.version_info < (3, 9))" >/dev/null 2>&1; then
      # Windows Python ends a printed line with CRLF; bash `read` keeps the \r in the last field
      # (so `== True` fails). Strip it here, once, and keep Python's own exit status.
      # -I: the current folder is the project, and a json.py there must not be imported by
      # `-c`. -I also drops PYTHONUTF8, hence -X utf8.
      $p -I -X utf8 "$@" | tr -d '\r'
      return "${PIPESTATUS[0]}"
    fi
  done
  return 127
}

# Call before the first git command in a folder: from then on, its repo config runs no command
# (see _git.py). If the helper fails, the fixed keys still apply.
safe_git() {
  local git_env
  git_env=$(pyrun -B "$(dirname "${BASH_SOURCE[0]}")/_git.py" env "$1") ||
    git_env='export GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL=none GIT_CONFIG_COUNT=5 GIT_CONFIG_KEY_0=core.fsmonitor GIT_CONFIG_VALUE_0=false GIT_CONFIG_KEY_1=core.hooksPath GIT_CONFIG_VALUE_1=/dev/null GIT_CONFIG_KEY_2=log.showSignature GIT_CONFIG_VALUE_2=false GIT_CONFIG_KEY_3=diff.submodule GIT_CONFIG_VALUE_3=short GIT_CONFIG_KEY_4=status.submoduleSummary GIT_CONFIG_VALUE_4=false'
  eval "$git_env"
}

# One path form for every comparison and key: forward slashes, as `git rev-parse` prints them
# on Windows (a C:\x path from a test or an env var becomes C:/x)
fwd() { printf '%s' "${1//\\//}"; }

# A hash of stdin, with the tool this machine has (shasum is not on every Git Bash)
sha() {
  if command -v shasum >/dev/null 2>&1; then shasum; else sha1sum; fi
}
