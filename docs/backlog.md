# Backlog

Work on this repo that is planned but not built. The table is in the recommended order.

- An item here is a "later", not a "no".
- An item keeps its number, because decisions and plans name it. A new item gets the next free number, also when an older one is gone.
- "Done when" is a result that a reader can check.
- When an item is done, remove it here in the same commit. If it was a design decision, add a row to [decisions.md](decisions.md).

| # | Item | First step | Done when |
|---|---|---|---|
| 1 | Check the `apt` and `winget` package names on a real computer | Run `scripts/check-package-names.sh winget` on Windows | The script reports no unknown name, and the README drops its note |
| 2 | Run more tests on Windows | Read the skip list of the Windows CI job | Each skip that is left names a tool that Windows does not have |
| 3 | Measure the time of the status line, which starts Python at each refresh | Time 25 runs in a repo with a few changes | A median for each OS is recorded, and a slow OS shows the branch only |
| 4 | Limit the length of a command that the guards read | Time the guards with a command of 100 KB | A command over the limit is denied with a message, and each command below it is judged well within the hook timeout |
| 5 | Run the GitLab job of the local CI on a real GitLab server | Run `scaffold.py other <dir> --ci --server gitlab` in a test project there, add one check, and open a merge request | The job passes with a good check and fails with a bad one, and `GUIDE.md` and the `setup-repo` skill no longer say that it is untested |
| 6 | Test the `protect-main` hook in a real Claude Code sandbox | On a computer with safe-lean and Git 2.54, run `install.py --only protect-main` and let Claude commit on `main` of a test repo through a script | The commit is refused in the sandbox and outside it, a commit on a branch works, and `docs/SETUP.md` names the result |
