# Changelog

All notable changes to Maxse are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- Gated `click` and `type_text` registration on `desktop.enabled` via `ToolRegistry.unregister` and `sync_desktop_tools(registry, desktop)` across `build_tools`, chat `/desktop on|off`, and web `POST /api/desktop`, so models are not offered desktop tools and users are never prompted to approve them when desktop control is off (`DesktopControl.get_driver()` still refuses direct calls when disabled).
- Clarified `SYSTEM_PROMPT` to identify Maxse, document `/voice` and `/speak on|off`, forbid opening Google Assistant or inventing external URLs for voice requests, and avoid calling `gmail_search`, `read_document`, or `open_target` for identity/chat questions.
- Rejected URL-scheme inputs in `read_document` before `guard.check`, returning a clear message that only local file paths are accepted.
- Updated `install.sh` and `packaging/macos/build_app.sh` to support `--with-voice`, `--with-desktop`, `--with-browser`, and `--all` (running `playwright install chromium` when browser support is requested), prefer Python 3.12 (including Homebrew paths) over Python 3.14+, and recreate `$HOME_DIR/venv` when the existing venv Python version differs.

### Added
- Local-only screen vision (`describe_screen`) gated behind loopback providers (`127.0.0.1` / `::1`) per Decision D2, with optional `MAXSE_VISION_MODEL`, in-memory PNG capture via `maxse[vision]` (`pillow>=10.0`), and defense-in-depth refusals in model providers.
- Hands-free live voice mode (`/voice live`) powered by pure-Python float32 RMS VAD (`record_utterance_vad`), stop phrases, `speaker.wait()` anti-echo, `UserContent` logging, and typed-only approvals (Decision V3).
- Windows spoken replies via PowerShell `System.Speech.Synthesis.SpeechSynthesizer` (`shell=False`, `MAXSE_SPEAK_TEXT` environment variable, zero script interpolation), enabling `/speak on|off` on both macOS and Windows.
- Web UI parity: Outlook OAuth sign-in/cancel/sign-out (`/api/outlook/*`), voice/live voice/speak endpoints (`/api/voice/*`), `outlook` / `voice` / `screen_vision` fields on `/api/status`, click-only approvals, zero browser storage, and strict CSP.
- Added `vision = ["pillow>=10.0"]` to `pyproject.toml`, `--with-vision` (and inclusion in `--all`) to `install.sh` and `packaging/macos/build_app.sh`, and updated `SYSTEM_PROMPT`, `PRIVACY.md`, `docs/macos-permissions.md`, `README.md`, and `docs/DECISIONS.md` (Decision 43).
- Optional `voice` extra (`faster-whisper>=1.0`, `sounddevice>=0.4`) with lazy imports and a clear install message when absent.
- Local-first `src/maxse/voice/` module: in-memory push-to-talk recording (`record_until_enter`), lazy on-device transcription (`FasterWhisperTranscriber` with `MAXSE_VOICE_MODEL`, `MAXSE_VOICE_LANGUAGE`, and explicit download consent into `MAXSE_HOME`), and macOS-only spoken replies (`speak` / `SpeechPlayer` using `["say", text]` with `shell=False`).
- Chat commands `/voice`, `/speak on`, `/speak off`, and `/help` (with spoken replies off by default, transcript confirmation before sending, and typed-only approvals).
- Updated `PRIVACY.md`, `docs/macos-permissions.md`, `README.md`, and `docs/DECISIONS.md` (decisions V1–V5 and model download consent).

## [0.2.1] - 2026-12-21

### Fixed
- Fixed `Find-Python311` in `install.ps1` to return `,@("python")` as a single-item array, checked `$LASTEXITCODE` after each native command, and added a PowerShell parser check in CI on `windows-latest` (T1).
- Updated Outlook message ID validation in `src/maxse/connectors/outlook.py` (`[A-Za-z0-9_=-]+`) so real Microsoft Graph IDs ending in `=` are accepted while `../x`, `a/b`, and `a!b` are rejected with no network call, and updated `SECURITY.md` to match (T3).
- Fixed the `[0.1.0]` reference link in `CHANGELOG.md` to point to commit `29ea264` instead of a non-existent `v0.1.0` tag (T5).
- Fixed `tests/test_policy.py` for Windows CI runners (`symlink_to` privilege check and cross-platform `tmp_path / "System"` test directory).

### Changed
- Disclosed all files written outside Maxse's folders (`install.sh` launcher, `install.ps1` Start Menu shortcut, and opt-in login items) in `AGENTS.md` and `PRIVACY.md`, made `install.sh` print the launcher path and removal command, and added an Uninstall section to `README.md` (T2).
- Built the web tool `User-Agent` header dynamically from `maxse.__version__` in `src/maxse/tools/web.py` and updated `PRIVACY.md` to match (T4).
- Added [docs/FREEFALL-ASSESSMENT.md](docs/FREEFALL-ASSESSMENT.md) and recorded binding decisions D1–D3 and CI run 3 findings in [docs/DECISIONS.md](docs/DECISIONS.md) (T6).

## [0.2.0] - 2026-12-11

### Added
- Browser Google sign-in flow in the local web interface (`POST /api/google/signin`, `/api/google/cancel`, `/api/google/signout`, and live status updates) without ever exposing OAuth tokens to the page or events.
- Shared OAuth 2.0 + PKCE loopback redirect handler (`src/maxse/connectors/oauth.py`) reused across connectors.
- Microsoft Outlook Mail and Calendar connector (`outlook_search`, `outlook_read`, `outlook_send`, `outlook_calendar_events`) using public-client PKCE in chat (`/outlook signin`, `/outlook signout`), plus `docs/outlook-setup.md`.

## [0.1.0] - 2026-12-10

### Added
- Stateless in-memory agent loop with streaming text, cancellation, step limits, and `--dry-run` planning.
- Model providers for local Ollama (with missing-model pull confirmation), Anthropic, and OpenAI-compatible servers.
- Tool registry with JSON schema validation, output truncation, and risk-tiered approval gate (`read`, `write`, `destructive`, `external`, `system`, `sensitive`).
- Filesystem guardrails, dangerous command blocklist, zip-slip protection, and non-destructive deletion via macOS Trash and Windows Recycle Bin.
- File, document (text, PDF, Word, Excel, OCR), shell, system, opt-in desktop, web search/fetch, and ephemeral Playwright browser tools.
- Google Gmail and Calendar connector with in-memory OAuth 2.0 + PKCE.
- Local-only web interface (`maxse gui`) with per-launch token, strict CSP, and no browser storage.
- Native macOS menu bar (`rumps` + LaunchAgent login item) and Windows system tray (`pystray` + Win32 global hotkeys + Run key login item).
- User installers (`install.sh`, `install.ps1`), PyInstaller + DMG / Inno Setup packaging, privacy test suite, and security documentation.

[Unreleased]: https://github.com/Jashu0105/maxse/compare/v0.2.1...HEAD
[0.2.1]: https://github.com/Jashu0105/maxse/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/Jashu0105/maxse/compare/29ea264...v0.2.0
