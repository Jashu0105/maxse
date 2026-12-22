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

## Version 0.2.1: fix pass and assessment record (21 December 2026)

34. **Step 0 — CI run 3 on `eff34bb` ("Release 0.2.0", workflow run `48752832772`):**
    - Passed: `security`, `lint`, `package-check`, `ubuntu-latest` (Python `3.11` and `3.12`), `macos-latest` (Python `3.11` and `3.12`), `installers (macos-latest)`, and `installers (windows-latest)`.
    - Failed: `windows-latest / Python 3.11` (`Run pytest`) and `windows-latest / Python 3.12` (`Run pytest`) due to POSIX assumptions in `tests/test_policy.py` (`symlink_to` privilege errors without Developer Mode and POSIX `Path("/System")` in `test_system_folders_never_writable_even_when_allowed`). Fixed `tests/test_policy.py` on `fix/0.2.1` to skip symlink creation cleanly on `OSError` and test denied folders with `tmp_path / "System"`.
35. **Binding decisions D1–D3 (21 December 2026):**
    - **D1:** Base `fix/0.2.1` directly on GitHub `main` at `eff34bb` with nothing merged from any other copy.
    - **D2:** Screen frames and voice audio may only be sent to loopback Ollama or an OpenAI-compatible server bound to `127.0.0.1` or `::1` (never to cloud providers). Recorded now; nothing implemented in `0.2.1`.
    - **D3:** Assessment-only for Freefall (`docs/FREEFALL-ASSESSMENT.md`, status: **not started**); no Freefall code copied, imported, or vendored.
36. **T1 — `install.ps1` array unrolling, `$LASTEXITCODE` checks, and Windows PowerShell parse CI gate.** `Find-Python311` returns `,@("python")` so PowerShell does not unwrap a one-item array into a string; every native command checks `$LASTEXITCODE -ne 0`; `.github/workflows/ci.yml` runs `Parser::ParseFile('install.ps1', ...)` on `windows-latest`.
37. **T2 — Full disclosure of installer artifacts outside Maxse's folders.** `AGENTS.md`, `PRIVACY.md`, `install.sh`, and `README.md` document `$MAXSE_BIN/maxse`, `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Maxse.lnk`, opt-in login items, and exact uninstall steps for macOS, Linux, and Windows.
38. **T3 — Outlook Graph message ID allowlist (`[A-Za-z0-9_=-]+`).** Microsoft Graph REST message IDs use URL-safe Base64 characters plus trailing `=` padding (`A-Za-z0-9_-=`), so `=` is allowed while `..`, `/`, and `!` are rejected before any network call, and `SECURITY.md` matches the exact rule.
39. **T4 — Dynamic `User-Agent` from `maxse.__version__`.** `src/maxse/tools/web.py` builds `USER_AGENT` from `maxse.__version__` (`Maxse/<version> (personal assistant; respects robots.txt)`) and `PRIVACY.md` matches.

## Voice input and spoken replies (macOS first)

40. **Binding decisions V1–V5 and speech model download consent:**
    - **V1 — Push-to-talk via Enter.** Press Enter to start recording and press Enter to stop. Hold-to-talk requires a system-wide hotkey and is out of scope.
    - **V2 — On-device speech-to-text, in-memory audio only.** Audio is recorded at 16 kHz mono float32 PCM into an in-memory buffer, transcribed locally via `faster-whisper`, and discarded. Audio is never written to a file, never logged, and never sent to any network service. Transcripts appear in logs only wrapped in `UserContent`.
    - **V3 — Approvals stay typed.** Voice input can never answer an `Allow?` prompt. `ConsoleGate` reads a typed line only, even if a confirmed voice transcript is `"yes"` or `"y"`.
    - **V4 — Spoken replies via macOS `say`.** Off by default, toggled in chat with `/speak on` and `/speak off`, invoking `["say", text]` with `shell=False` and terminating the process on Ctrl+C, `/speak off`, exit, or the next message. Other systems receive `"spoken replies are only available on macOS for now"`.
    - **V5 — Transcript confirmation before sending.** `/voice` prints the transcript and prompts `Send? [Y/n] `; Enter (or `y`/`yes`) sends it as a normal task and `n` (or any other response / EOF / Ctrl+C) cancels with no model call.
    - **Model download consent and lazy `MAXSE_HOME` creation.** Downloading a missing `faster-whisper` model is a network call, so Maxse asks `"The speech model '<name>' is not installed. Download it now (about 150 MB)? [y/N] "` (size tailored to known models) and downloads only on `y`/`yes`. Weights are stored under `MAXSE_HOME/models` (default `~/.local/share/maxse/models`), never elsewhere, and the directory is created only after consent so normal sessions and privacy tests leave zero files on disk.
    - **Chat-only entry point and optional extra.** No `maxse voice` subcommand is added; `/voice`, `/speak on|off`, and `/help` live inside chat. `faster-whisper` and `sounddevice` live in the optional `voice` extra and are imported lazily; when missing, `/voice` prints `"voice input needs the voice extra: pip install 'maxse[voice]'"` and chat continues.
    - **Mypy strict overrides for optional voice extras.** `faster_whisper`, `sounddevice`, and their `.*` submodules are listed in `[tool.mypy.overrides]` so strict type checking passes when `maxse[voice]` is not installed.

## Desktop control gating fix (21 December 2026)

41. **Hide desktop tools from the registry when desktop control is off.** `build_tools` no longer registers `click` and `type_text` unconditionally. `ToolRegistry.unregister(name)` removes a tool (raising `ValueError` if absent), and `sync_desktop_tools(registry, desktop)` keeps the registry aligned with `desktop.enabled` at startup (`build_tools`), on chat toggles (`/desktop on` and `/desktop off`), and on web toggles (`POST /api/desktop`, holding `WebApp._lock`). `sync_desktop_tools` is defined in `src/maxse/tools/desktop.py` and imported by both `src/maxse/cli/main.py` and `src/maxse/ui/web/server.py` so both entry points call the exact same helper without introducing a `ui -> cli` circular import. `DesktopControl.get_driver()` keeps its `ToolDenied` refusal unchanged for direct callers.

## UX, installer, and `read_document` hardening (21 December 2026)

42. **Identity/voice system prompt, URL rejection in `read_document`, and Python 3.12 / extras installer flags.**
    - `SYSTEM_PROMPT` explicitly identifies Maxse as a local-first cross-platform personal AI assistant, directs voice requests to `/voice` and `/speak on|off` (never Google Assistant or invented external URLs), and forbids calling `gmail_search`, `read_document`, or `open_target` for identity/chat or Maxse-feature questions.
    - `read_document` rejects inputs starting with a URL scheme (`^[a-zA-Z][a-zA-Z0-9+.-]*://`) before calling `guard.check`, returning a clear error directing web reads to `fetch_page` without rejecting Windows drive paths like `C:\...`.
    - `install.sh` and `packaging/macos/build_app.sh` add `--with-voice`, `--with-desktop`, `--with-browser`, and `--all`, run `playwright install chromium` when browser support is requested, prefer Python 3.12 (including `/opt/homebrew/bin/python3.12` and `/usr/local/bin/python3.12`) over Python 3.13+ so binary wheels like `faster-whisper`/`av` install cleanly, warn if falling back to Python 3.14+, and recreate `$HOME_DIR/venv` with `--clear` in `install.sh` when the existing venv's Python minor version differs.

## Local-only screen vision, hands-free live voice, Windows speech, and Web UI parity

43. **Loopback-only `describe_screen`, VAD `/voice live`, Windows SAPI speech, Web UI parity, and `vision` extra.**
    - **Screen vision (Decision D2 enforced in depth):** `describe_screen` (`risk="read"`, `sensitive=True`) lives behind `ScreenControl.allowed = is_loopback_provider(settings)` and `sync_screen_tools(registry, screen, vision_provider_factory)` in `build_tools` (which keeps its 5 positional args backward compatible and adds optional `screen` and `vision_provider_factory`). Capture uses lazy `PIL.ImageGrab.grab()` into an in-memory PNG (`BytesIO`), sends a single transient `Message` with `images=(b64,)` to the loopback vision provider (default `settings.model`, overridden by `MAXSE_VISION_MODEL`), deletes raw PNG and base64 strings in `finally`, and returns concatenated text only so no image bytes ever enter conversation history. Ollama, OpenAI-compatible, and Anthropic providers enforce `is_loopback_url` and raise `ProviderError` on any non-loopback or cloud image call.
    - **Hands-free live voice (`/voice live`):** `record_utterance_vad` records 16 kHz mono float32 PCM strictly in memory using pure-Python `struct.iter_unpack("<f", ...)` RMS energy detection, a `deque` pre-roll buffer, and configurable `MAXSE_VOICE_SILENCE_THRESHOLD` / `MAXSE_VOICE_SILENCE_SECONDS` / `MAXSE_VOICE_MAX_SECONDS`. The chat loop waits on `speaker.wait()` before listening to avoid self-echo, checks `is_stop_phrase`, logs transcripts exclusively via `UserContent`, runs tasks with the typed-only `ConsoleGate` (Decision V3), speaks replies when `speaker.supported()`, and exits cleanly on stop phrases, Ctrl+C, or `VoiceExtraMissing`.
    - **Cross-platform spoken replies:** `SpeechPlayer` supports both macOS (`["say", text]`, `shell=False`) and Windows (`powershell.exe -NoProfile -Command` calling `System.Speech.Synthesis.SpeechSynthesizer.Speak($env:MAXSE_SPEAK_TEXT)` with `shell=False` and user text passed strictly via the `MAXSE_SPEAK_TEXT` environment variable — zero script interpolation, zero temp files). `OSName.OTHER` prints `SPEAK_UNAVAILABLE_MESSAGE`.
    - **Web UI parity:** `WebApp` gains optional `outlook`, `speaker`, `voice_recorder`, `transcriber_factory`, and `screen_vision_allowed` kwargs; adds `/api/outlook/signin`, `/api/outlook/cancel`, `/api/outlook/signout` (mirroring Google OAuth PKCE); adds `/api/voice/listen` (`{"live": bool}`), `/api/voice/stop`, `/api/voice/speak` (`{"enabled": bool}`); and extends `/api/status` with `outlook`, `voice`, and `screen_vision`. Single-shot voice fills `#task-input` for user confirmation (Decision V5); live voice submits turns hands-free while approvals remain strictly click-only Allow/Deny cards (Decision V3). Replies are spoken in `_run_task_worker` only when `self._speak_enabled` is `True`, and `stop()` cancels both voice listening and speech playback. Zero browser storage, zero remote URLs in static files, strict CSP, and zero new external network destinations.
    - **Packaging & docs:** Added `vision = ["pillow>=10.0"]` to `pyproject.toml` and `--with-vision` (included in `--all`) to `install.sh` and `packaging/macos/build_app.sh`. Updated `SYSTEM_PROMPT`, `PRIVACY.md`, `docs/macos-permissions.md`, `README.md`, and `CHANGELOG.md`.
