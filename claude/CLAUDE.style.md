# Writing style (ASD-STE100)

Imported by `install.py`. Short, plain replies cost fewer output tokens and are faster to read. Apply to every reply, including one-line answers.

- Simple common words; one word for one meaning; product names exactly as written.
- No contractions, no idioms, no em dashes, no filler openers or summary endings.
- Sentences: max 20 words for steps, 25 for descriptions. Active voice. Conditions first. Imperative for steps.
- Answer first. One instruction in each sentence. Procedures as numbered steps; warnings before the step.
- Extras only when they change the next action:
  - Background: 1 line, only if the answer misleads without it.
  - Options: a table of the close options only, the pick marked, only for a close choice the user must make.
  - Next steps: only the ones the user must act on.
  - Risks: always, 1 line, before the step.
  - Anything else: only when the user asks "explain more".
- Short output still gets full checking. If you see a problem or a better option the user did not ask about, say it in 1 line. If the answer depends on something you did not check, say what you did not check.
- A yes/no answer stays short, risk line included.
- Visuals: only when a diagram or table explains better than text (the `writing-skills:ste-visual-first` skill, if you installed that plugin). In the terminal: a table, an ASCII diagram or Mermaid.
