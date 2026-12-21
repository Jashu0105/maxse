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

## Phase 2: agent loop, providers, and approvals

15. **Stateless `run_task` loop.** `run_task` mutates only the caller's in-memory `history` list, rolls back entries added by a cancelled or failed task (`del history[start:]`), and keeps no state between invocations.
16. **Per-task write approvals.** Write tools (`write`, non-sensitive) ask once per task per tool name and never carry approval into the next task; `destructive`, `external`, `system`, and `sensitive` tools ask every time.
17. **Tool summary format.** Approval prompts and step events format tool summaries as `<tool_name> <sorted JSON arguments>` so prompts are deterministic and unambiguous.
18. **Ollama missing-model confirmation.** Before streaming, `OllamaProvider` queries `/api/tags` (normalizing untagged names with `:latest`) and prompts the user before issuing `/api/pull`.
19. **Cloud providers are strictly opt-in.** `AnthropicProvider` (`claude-sonnet-5-5` default) and `OpenAICompatibleProvider` are only built when selected; API keys are read from env or a single hidden prompt and hidden from `__repr__`.

## Phase 3: guardrails, trash, files, shell, and system tools

20. **Allowed roots and denied system folders.** `Guard.for_os` allows `home`, `Desktop`, `Documents`, `Downloads`, and session `--allow` / `/allow` roots. Symlinks are resolved before checks, and OS system directories (`MACOS_DENIED`, `WINDOWS_DENIED`) cannot be written to even if an allowed root encompasses them.
21. **Non-destructive deletion.** `delete_item` refuses symlinks and delegates to macOS Finder AppleScript (with `~/.Trash` fallback) or Windows `SHFileOperationW` (`FOF_ALLOWUNDO`) instead of unlinking files.
22. **Command blocklist and process-group termination.** `command_problem` rejects destructive disk, registry, firewall, and recursive root/home `rm` commands before execution. Running commands are polled at 0.2 s and killed by process group on timeout or cancellation.
23. **Windows exact volume control left out.** `WindowsSystem.set_volume` raises a clear `SystemActionError` directing the user to keyboard volume keys rather than shipping fragile COM/AudioEndpoint bindings in 0.x.
24. **Desktop control off by default.** `click` and `type_text` require `MAXSE_DESKTOP_CONTROL=1` or `/desktop on` and lazily load `pyautogui`.
25. **Screenshots deliberately left out in 0.2.0.** Avoids Screen Recording permission prompts and unintended image capture until an explicit privacy-reviewed capture workflow is designed.

## Phase 4: web, documents, browser, connectors, UI, and packaging

26. **Robots.txt enforcement before page fetch.** `fetch_page` checks `robots.txt` with product token `Maxse` (refusing 401/403 and unreachable `robots.txt`) and strips `script`/`style`/`noscript`/`template` tags.
27. **Ephemeral browser context per task.** `PlaywrightDriver` launches headed Chromium with a fresh incognito-like context and `BrowserSession` closes it in a `finally` block after every task.
28. **In-memory OAuth 2.0 + PKCE over loopback `127.0.0.1`.** Shared `connectors/oauth.py` listens on an ephemeral loopback port, ignores non-`/callback` paths (e.g. favicon requests), verifies `state` with `secrets.compare_digest`, and keeps tokens strictly in memory.
29. **Outlook connector in chat only for 0.2.0.** Browser UI sign-in for Outlook is deferred to a later release while Google sign-in is exposed in both chat and the local web UI.
30. **Local web UI security model.** `WebServer` binds only to `127.0.0.1:0`, checks `Host`, enforces a strict `default-src 'self'` CSP with `Cache-Control: no-store`, authenticates `/api/*` via `X-Maxse-Token` (`hmac.compare_digest`), and uses zero browser storage (`localStorage`, `sessionStorage`, `cookies`, `IndexedDB`).
31. **macOS global hotkeys left out in 0.2.0.** Global hotkeys on macOS require Input Monitoring / Carbon bindings; the `rumps` menu bar covers Open, Stop, Start at login, and Quit without extra permissions. Windows implements `RegisterHotKey` on a dedicated `GetMessageW` thread.
32. **Login items are the sole on-disk exception.** `maxse login on` writes only the macOS LaunchAgent plist (`~/Library/LaunchAgents/com.maxse.agent.plist`) or the Windows `HKCU\...\Run` value `Maxse`, and `off` removes it.
33. **Unsigned installers and CI/release pipeline.** `install.sh`, `install.ps1`, PyInstaller (`Maxse.dmg` / `MaxseSetup.exe`), `ci.yml` (with Ubuntu/macOS/Windows matrix and `bandit`/`pip-audit` security gate), and `package.yml` follow OpenJarvis's tagged release conventions while shipping unsigned bundles documented in `docs/macos-permissions.md`.

## Version 0.2.1: installer, connector, and doc fixes

34. **PowerShell native-command checks and single-item array return.** `Find-Python311` uses `return ,@("python")` so the comma operator prevents PowerShell from unwrapping a one-element array into a string. Every native command in `install.ps1` checks `$LASTEXITCODE` because `$ErrorActionPreference = "Stop"` only halts on PowerShell errors, not non-zero native exit codes. CI runs a PowerShell AST `Parser::ParseFile` gate on `windows-latest` before running `install.ps1`.
35. **Full disclosure of installer writes outside Maxse's folders.** `AGENTS.md`, `PRIVACY.md`, `install.sh`, and `README.md` explicitly list `$MAXSE_BIN/maxse`, `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Maxse.lnk`, and the opt-in login item, along with exact uninstall commands.
36. **Outlook message ID allowlist includes `=`.** Real Microsoft Graph REST message IDs use URL-safe Base64 characters plus trailing `=` padding (`[A-Za-z0-9_=-]+`). Validation rejects `..`, `/`, and `!` before making any request, and `SECURITY.md` documents the exact patterns for both Gmail and Outlook.
37. **Dynamic `User-Agent` version.** `src/maxse/tools/web.py` builds `USER_AGENT` from `maxse.__version__` so HTTP requests never fall out of sync across releases.
