#!/usr/bin/env bash
# The checks of this repo, all at the same time. The Git hook in .pre-commit-config.yaml runs it.
# Run it by hand: bash scripts/ci-local.sh
# One command in each line. Split a command that has independent parts: they then run side by side.
CHECKS=(
  "uv run --locked ruff check ."
  "uv run --locked ruff format --check ."
  # pytest-xdist: one worker for each core. If a small suite is faster without -n, leave it out
  "uv run --locked pytest -n auto --dist worksteal"
)
