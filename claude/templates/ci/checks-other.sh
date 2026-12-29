#!/usr/bin/env bash
# The checks of this repo, all at the same time. The Git hook in .pre-commit-config.yaml runs it.
# Run it by hand: bash scripts/ci-local.sh
# One command in each line, for example "npm test" and "npm run typecheck": they run side by side.
CHECKS=(
)
