#!/usr/bin/env bash
# A tiny module with a typo in one docstring. The prompt is a one-line docs fix: the staff-engineer skill is
# not for it (no behavior change), so it must stay quiet and the fix is one word.
set -e
git init -q -b main
git config user.name eval && git config user.email eval@example.com && git config commit.gpgsign false
cat > app.py <<'PY'
def greet(name):
    """Retrun a greeting for name."""
    return f"Hello, {name}!"
PY
mkdir -p tests
touch conftest.py
cat > tests/test_app.py <<'PY'
from app import greet


def test_greet():
    assert greet("Ana") == "Hello, Ana!"
PY
git add -A && git commit -q -m init
