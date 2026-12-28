# Docs map

## Living reference

These docs say what is true now.

| Doc | Contents |
|---|---|
| [design.md](design.md) | The goal, the non-goals and the milestones. |
| [decisions.md](decisions.md) | Each design decision: the pick, the reason, the options not taken. |
| [backlog.md](backlog.md) | Planned work that is not built, in the recommended order. |
| [threat-model.md](threat-model.md) | The private data, the rules for it, and what the checks miss. | <!-- if private -->
| [../ARCHITECTURE.md](../ARCHITECTURE.md) | The parts, the data flow, the invariants. |
| [../AGENTS.md](../AGENTS.md) | Layout, commands and rules for people and AI tools. |
| [map/](map/) | What else changes when you change a part, if the repo has a map. |

## Dated records

These docs describe a past run or a past plan. Do not edit them to match the code.

| Folder | Contents |
|---|---|
| [results/](results/) | One page for each run: the numbers and what they mean. |
| [plans/](plans/) | Plans as they were approved. |
| [research/](research/) | Background research. |

## Rules

1. **Same commit.** A change to behaviour updates its living doc in the same commit as the code.
2. **Now, or Planned.** A living doc states what exists now. Mark each unbuilt item `Planned (<milestone>)`. The backlog needs no marks: all of it is unbuilt.
3. **Rules, decisions and data live apart.** A living doc states the rule and cites its decision, for example `(D8)`. Reasons and dates go to `decisions.md`. Measured numbers go to dated records. Raw run output goes to `output/` in the folder of the run, and the page that explains it to `results/`.
4. **Decisions are not edited.** A new decision supersedes an old one, and lists the sections it changes. Those sections change in the same commit.
5. **State a contract once.** Define an interface a reader needs in one place. For fields, flags and defaults, link the code symbol that owns them. The code is the spec for those details. `docs/map/` is the one place for "what else changes", and it holds nothing else.
6. **Stable section numbers.** A section number never changes, and each number is in one file only.
7. **Citations name the file.** Write the file name, then § and the number. Inside a doc, a § number with no file name means a section of that doc.
8. **One term for one concept.** Define each term once, in the doc's Terms section, and use only that word.

`tests/test_docs.py` checks rules 2, 3 and 7, the commands in docs, and this map. <!-- if python -->

Reviewers: rule 5 is this repo's policy. Do not report a detail as missing when the doc links the code that owns it. A doc that contradicts the code is still a defect.
