# Docs map

These docs say what is true now. A change updates its doc in the same commit.

| Doc | Contents |
|---|---|
| [../README.md](../README.md) | What the setup does, how to install it, how to undo it. |
| [../GUIDE.md](../GUIDE.md) | Daily use. |
| [guide.html](guide.html) | Built from `GUIDE.md` by `docs/build.sh`, with the style in `docs/guide.css`. Do not edit it. |
| [SETUP.md](SETUP.md) | How each piece works: hooks, permissions, sandbox, plugins. |
| [decisions.md](decisions.md) | Each design decision: the pick, the reason, the options not taken. |
| [backlog.md](backlog.md) | Planned work that is not built. |
| [../CHANGELOG.md](../CHANGELOG.md) | What changed in each version. |
| [../AGENTS.md](../AGENTS.md) | Layout, commands and rules for people and AI tools. |
| [../claude/LAYOUT-RULES.md](../claude/LAYOUT-RULES.md) | The folder rules for every project, also this one. |
| [../claude/evals/CONTEXT.md](../claude/evals/CONTEXT.md) | How to run and add an eval of the plugin. |

## Rules

1. **Now.** A doc states what exists now. Planned work goes in `docs/backlog.md`.
2. **Reasons live in one place.** A doc states the rule and cites its decision, for example `(D8)`. The reason stays in `docs/decisions.md`.
3. **Decisions are not edited.** A new decision supersedes an old one and names the sections that it changes.
4. **One owner for each fact.** For flags, fields and defaults, link the code or the file that owns them.
