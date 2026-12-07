# Decisions

A record of choices made while building Maxse. Newest phase at the bottom.

## Phase 1: foundation

1. **Build backend: hatchling.** Pure Python, supports the `src/` layout, no extra tooling.
2. **Python 3.11 or newer.** Gives `tomllib` and modern typing.
3. **Settings come only from environment variables,** held in a frozen dataclass. There is no config file, so nothing is written to disk.
4. **Defaults:** provider `ollama`, model `llama3.2:3b` (small enough for 8 GB RAM), step limit 25 with a maximum of 500.
5. **Logging goes to the console (stderr) only.** A `UserContent` marker redacts user text. Tracebacks are dropped entirely, because they can include file paths and values.
6. **Maxse's logger gets a `NullHandler` at import.** If nothing configures logging, Maxse prints nothing and stores nothing.
7. **The phase 1 chat echoes input and keeps no history.** History arrives in phase 2 and stays in memory.
8. **`--verbose` and `--dry-run` work before or after the subcommand.** A subcommand default is suppressed so it can't overwrite a flag given earlier.
9. **Ctrl+C exits with code 130 and no traceback. Ctrl+D in chat exits with code 0.**
10. **The privacy test uses a minimal environment.** It passes through only `PATH` and the Windows system variables, and points every home, temp, and XDG directory at an empty sandbox. Inheriting the developer's full environment could hide writes that depend on local settings.
11. **CI runs macOS and Windows on Python 3.11 and 3.12.** Linux isn't in the CI matrix because Maxse targets macOS and Windows. The code still runs on other systems.
12. **The CLI warns when it runs on an unsupported OS** and continues.
13. **License: Apache-2.0,** matching OpenJarvis. Phase 1 copies no OpenJarvis code.
14. **The repo is private until the first working release.**
