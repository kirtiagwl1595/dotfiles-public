# ui-picks

The `unslop-ui` skill, copied from [felipebasurto/unslop-ui](https://github.com/felipebasurto/unslop-ui) at commit `073666a` (version 2.0.0), MIT licence (see `LICENSE`). It finds filler copy, decoration, visual noise and chart clutter on a screen, shows a change list, and edits after a yes.

Cost: the description adds about 60 tokens to each session. The skill adds about 5,000 tokens when it runs.

```bash
claude plugin install ui-picks@dotfiles-public
claude plugin disable ui-picks@dotfiles-public --scope local  # off in this repo only
```

## Text that must stay

Write it in `.unslop-ui/taste.md` in the project, under `## Keep`. `## Off` turns a rule off. Format: `skills/unslop-ui/references/taste.md`.

## Local changes to the copy

Both are in `skills/unslop-ui/SKILL.md`; `tests/test_writing_skills.py` checks them.

1. The description is shorter.
2. Step 5: it always shows the change list and waits for a yes. If nobody can answer, it edits nothing. The original edits at once, and deleting is its default fix.

Not copied: `agents/openai.yaml` (for Codex) and the images.

Reviewed 2026-12-25: text only, with no scripts, hooks or MCP servers. A check for hidden Unicode characters found none.

## Update on purpose

1. Compare the newest commit of `skills/unslop-ui/` upstream with the folder here, and read every changed line.
2. Copy it, and make the 2 local changes again.
3. Set the new commit here and in `.claude-plugin/plugin.json`, and bump `version`.
