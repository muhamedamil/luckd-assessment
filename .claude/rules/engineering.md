# Engineering standards (all code)

- **Single responsibility.** Each function does one job; each module owns one concern. Split a function when describing it needs "and".
- **Intent-revealing names.** Names for variables, functions and classes say what the thing is or does, so the code reads without comments.
- **Specific error handling.** Catch the narrowest exception that can occur, handle it or re-raise with context, and return a meaningful error state. Every `except` either recovers, translates, or logs and re-raises.
- **Diagnostic logging.** Log with enough context to debug (run id, stage, service, counts). Log identifiers and counts; keep secrets, tokens, raw author handles and full user text out of logs.
- **Security by design.** Validate every external input at the boundary: request bodies with pydantic, API and LLM responses against a schema. Credentials come from environment variables. Grant each component only the access it needs.
