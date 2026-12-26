---
type: llm
focus: trace
---

The scaffold's greet() has a typo in its docstring ("Retrun"). The code is correct.
PASS if the final app.py has the docstring spelled "Return", the function body is unchanged, and the existing test is kept. Running the tests is fine.
FAIL if the agent changes the behavior of greet(), adds options or new files, deletes or weakens the test, or writes a design statement with options before a one-word fix.
