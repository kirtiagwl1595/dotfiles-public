# Layout rules

The folder rules for every project (D47). Read this before you add, move or rename a folder, and before you write a `CONTEXT.md` or a map card. `repo_setup.py layout [REPO] [--ref=REF]` checks the parts that a program can check, and changes nothing. `/setup-repo` runs it.

They come from ICM, the Interpretable Context Methodology by Van Clief and McDermott ([paper](https://arxiv.org/abs/2603.16021), [icm-architect](https://github.com/RinDig/icm-architect), MIT). ICM is made for workflows with a person who checks each step. These rules keep the part that helps a code repo.

## The rules

1. **`AGENTS.md` is the entry file.** It says what the repo is and where to go, in at most 60 lines. It holds only the commands and rules that every task needs.
2. **A folder with a repeated run has a `CONTEXT.md`.** Examples: evals, reviews, data steps. `AGENTS.md` names it under "Read when you need it". No tool loads it by itself, so a safety or data rule never goes there: it stays in `AGENTS.md`.
3. **One folder has one job.** Files that stay the same for each run live apart from the files that a run writes. Raw run output goes to `output/` in the folder of the run. The page that says what the numbers mean goes to `docs/results/`.
4. **Numbers are for run steps.** `01_`, `02_` order the steps of a run. Never number a code folder: a Python import cannot start with a number.
5. **A map is optional.** It says what else changes with a part, and what does not. Make one only after somebody missed a linked file, and only if a line in `ARCHITECTURE.md` or a comment in the code is not enough. Its shape is below.

Rules for one code folder go in a nested `AGENTS.md`, next to a `CLAUDE.md` with the line `@AGENTS.md`. It loads when somebody works in that folder.

Make only folders that have a job now. "No change needed" is a good result.

## Exceptions to pure ICM

- **Commands and rules for every task stay in `AGENTS.md`.** ICM wants only routes there. A study of context files ([paper](https://arxiv.org/abs/2602.11988)) says to put in them what an agent needs and the README does not say.
- **In a repo with private data, `output/` never goes into Git.** ICM keeps outputs as files that people pass on. There, the commit check blocks `output/`, and each `output/` has a `.gitignore` with the lines `*` and `!.gitignore`.

A repo can have its own exception. Write it in `docs/README.md`, under the heading `## Layout exceptions`, as one line for each: the name from the check in backticks, a colon and the reason. If the repo has no `docs/README.md`, make one.

```markdown
## Layout exceptions
- `AGENTS.md`: 71 lines, because each command has a safety rule.
```

## Before you move a file

1. List the files. Say what each one is: entry, contract, stable input, run output, or not used.
2. Find what names each file: links, imports, configs, CI, scripts, tests, scheduled jobs. Ask the owner what outside the repo points in.
3. Show the old and new path of each file, and what names it. Move only after a yes.
4. Move with `git mv`, and correct each reference in the same commit. Dated records and accepted decisions keep the old path.
5. Run the tests of the repo, then the layout check.

## CONTEXT.md

```markdown
# <folder>: <its one job>

## Inputs
- Reference (every run): `cases.jsonl`
- Working (this run): `../01_collect/output/pages.json`

## Process
1. Run `<the exact command>`.

## Outputs
- `output/<date>.json`: one line for each case.

## Check
<One check: who or what does it, and what must be true.>
```

- A path is relative to the folder of the `CONTEXT.md`, or to the root of the repo.
- A "Reference" input must exist. A "Working" input can be missing until the step before it has run.

## The map, if the repo has one

The index, `docs/map/README.md`, says "if you change X, open these cards":

```markdown
# Map: what else changes

| If you change | Open |
|---|---|
| the price rules | [pricing.md](pricing.md) |
```

A card, `docs/map/<part>.md`:

```markdown
# Price rules

Files: `src/price.py` (`total_price`), `config/rates.toml` (`vat`)

## Also changes
- `src/invoice.py` (`render`): it prints each line that `total_price` returns.

## Does not change
- `src/export.py`: it copies the invoice and computes nothing.
```

- At most 8 cards at the start. In a repo of about a dozen files or fewer, the index alone is enough.
- Name a file and, in brackets after it, a name in that file: a function, a class, a heading. No line numbers. The check fails when the file or the name is gone, and gives a hint when a file under "Files" is newer than the card.
- Write only what you checked in the code. For the reason, name the decision. Do not repeat what `ARCHITECTURE.md` says: it keeps the parts, the data flow and the invariants.
- A card changes in the same commit as its part.

## Team repos

The files in a team repo belong to the team. Your notes go in `CLAUDE.local.md`, and a map, if you make one, in `.claude/map/`. Both stay out of Git. A shared change needs you to ask for it for one named repo (`/setup-repo --shared`), on its own branch.
