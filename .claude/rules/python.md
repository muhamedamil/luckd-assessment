---
paths:
  - "**/*.py"
---

# Python standards (PEP 8, PEP 257, PEP 484)

- **Layout.** 4-space indentation. Line length 88 (formatter-enforced); docstrings and comments wrap at 72.
- **Naming.** `snake_case` for functions, methods, variables and modules; `PascalCase` for classes and exceptions; `UPPER_SNAKE_CASE` for module-level constants; `_leading_underscore` for internal helpers.
- **Imports.** At the top of the file, in three blank-line-separated groups: standard library, third-party, local modules.
- **Type hints.** Annotate every function signature and any non-obvious variable, e.g. `def score_aspect(mentions: list[Mention]) -> AspectScore:`.
- **Pythonic idioms.** Context managers (`with`) for connections, files and locks; `is None` / `is not None` for singletons; comprehensions when they read more clearly than the loop.
- **Docstrings and comments.** Triple-double-quoted docstrings on public modules, classes and functions saying what they do; inline `#` comments explain why a non-obvious decision was made.
