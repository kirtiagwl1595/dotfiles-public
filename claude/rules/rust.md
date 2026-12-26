---
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
---

# Rust rules

Loaded only when a Rust file is read or edited.

## Toolchain
- Install and update Rust with rustup (`rustup update`). Do not keep a second Rust install beside it, and never pipe an installer from the web into a shell.

## Before each commit
1. `cargo fmt --check`
2. `cargo clippy --all-targets -- -D warnings`
3. `cargo test`

Run `cargo check` after each edit: compiler errors are the fastest feedback. Fix the cause, never silence a lint with `#[allow]` unless a comment says why.

## Code
- Errors: return `Result` and use `?`. A CLI or a hook prints a message and exits with a code, never a panic.
- No `unwrap()` or `expect()` in code that ships (hooks, CLIs, services). Add `#![deny(clippy::unwrap_used, clippy::expect_used)]` to the crate root. Tests may use them.
- `#![forbid(unsafe_code)]` in every crate root, unless a design doc allows `unsafe` for one module.
- Prefer the standard library. Add a crate only when std cannot do the job. Prefer an official SDK, or a widely used crate at version 1.x or higher.
- Tests: unit tests in the module, integration tests in `tests/`.

## Release builds
- `[profile.release]`: `strip = true`, `lto = true`, `codegen-units = 1`. Add `panic = "abort"` only for a binary.
- `Cargo.lock` is committed for binaries.
