# AGENTS.md: rules for every Maxse phase

These rules apply to every change in this repo. Read them before writing code.

## Privacy (non-negotiable)

- Maxse stores no user data. Prompts, responses, conversation history, file contents, screenshots, clipboard contents, and task results live only in memory and are cleared when the process exits.
- Maxse writes no log files. Console logs only. WARNING by default, INFO with --verbose. User content is redacted.
- Temp files go in a per-task directory that is deleted in a `finally` block, even on error.
- API keys come from environment variables or a prompt once per session. They are held in memory and are never written to disk.
- Connector tokens are held in memory only. The user signs in again on each launch.
- No telemetry, analytics, crash reports, or update checks that include user content. Every network destination must be listed in PRIVACY.md before it ships.
- The only thing Maxse may write outside its own install folder is the launch-at-login entry, and only when the user turns it on. PRIVACY.md must list any new exception.

## Logging rules

- Pass any user, file, web, or tool text to the logger as a `UserContent` argument, never inside an f-string or %-formatted message. Example: `logger.info("task received: %s", UserContent(task))`.
- Don't log tracebacks from code that handles user data. The logging filter drops them, and new code should not rely on them.
- Don't attach file handlers. A test enforces this.

## Deletion

- "Delete" means move to the Trash (macOS) or Recycle Bin (Windows). Never hard delete. Phase 3 implements this.

## Code standards

- Python 3.11+ with full type hints. `mypy` must pass in strict mode, and `ruff check` and `ruff format --check` must pass.
- Use `pathlib`. No hardcoded user names, home paths, or machine paths.
- Tests run with `pytest`. No test may make a real network call.
- If a feature can't work on one OS, build the closest fallback, document it in the README compatibility table, and record the decision in docs/DECISIONS.md.

## Working style

- Don't ask the user questions. Make reasonable choices and record each one in docs/DECISIONS.md.
- Commit each phase with the phase name as the commit message.
