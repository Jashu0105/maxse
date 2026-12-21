# AGENTS.md: rules for Maxse

These rules apply to every change in this repository. Read them before writing code.

## Privacy (non-negotiable)

- Maxse stores no user data. Prompts, responses, history, file contents, screenshots, clipboard
  contents, and task results live only in memory and are cleared when the process exits.
- No log files. Console logs only (stderr). WARNING by default; INFO with `--verbose`. User text
  is always redacted in logs. Never log tracebacks from code that handles user data.
- No telemetry, analytics, crash reports, or update checks that include user content.
- Every network destination Maxse can contact is listed in `PRIVACY.md` before it ships.
- The only items written outside Maxse's own folders are:
  * `install.sh` writes a launcher script at `$MAXSE_BIN/maxse` (default `~/.local/bin/maxse`).
  * `install.ps1` writes the Start Menu shortcut `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Maxse.lnk`.
  * The login item, only when the user turns it on (turning it off removes what was written).

## Deletion

- "Delete" means move to the Trash (macOS) or Recycle Bin (Windows). Nothing is removed
  permanently, anywhere.

## Logging rules

- Pass any user, file, web, or tool text to the logger as a `UserContent` argument, never inside
  an f-string or `%`-formatted message. Example: `logger.info("task received: %s", UserContent(task))`.
- Never log tracebacks from code that handles user data. The logging filter drops them, and new
  code should not rely on them.
- Never attach file handlers. A test enforces this.

## Credentials

- API keys and OAuth tokens come from environment variables or a prompt, are held in memory only,
  and are never written to disk or shown in messages.

## Code standards

- Python 3.11+ with full type hints. `mypy` must pass in strict mode, and `ruff check` and
  `ruff format --check` must pass.
- Use `pathlib`. No hardcoded user names, home paths, or machine paths.
- Tests run with `pytest`. No test may make a real network call, except the loopback sign-in test,
  which uses `127.0.0.1` only.
- If a feature cannot work on one OS, build the closest fallback, document it in the README
  compatibility table, and record the decision in `docs/DECISIONS.md`.

## Working style

- Don't ask the user questions while building. Make a reasonable choice and record each one in
  `docs/DECISIONS.md`.
