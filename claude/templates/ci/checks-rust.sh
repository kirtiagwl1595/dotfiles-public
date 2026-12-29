#!/usr/bin/env bash
# The checks of this repo, all at the same time. The Git hook in .pre-commit-config.yaml runs it.
# Run it by hand: bash scripts/ci-local.sh
# cargo-nextest runs the tests of all test files side by side; cargo test takes one file after the other
tests="cargo test --locked"
if command -v cargo-nextest >/dev/null; then tests="cargo nextest run --locked"; fi
# A library crate also needs "cargo test --locked --doc": nextest runs no doc tests
CHECKS=(
  "cargo fmt --check"
  # Its own target folder: 2 cargo commands on one folder wait for each other
  "CARGO_TARGET_DIR=target/clippy cargo clippy --locked --all-targets -- -D warnings"
  "$tests"
)
