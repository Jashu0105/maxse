# Changelog

All notable changes to Maxse are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.1] - 2026-12-21

### Fixed
- Fixed `Find-Python311` in `install.ps1` to return `,@("python")` as a single-item array, added `$LASTEXITCODE` checks after every native command, and added a `windows-latest` PowerShell parser CI check.
- Updated Outlook message ID validation in `src/maxse/connectors/outlook.py` (`[A-Za-z0-9_=-]+`) to accept real Microsoft Graph IDs ending in `=` while rejecting `../x`, `a/b`, and `a!b` before any network call.
- Fixed the `[0.1.0]` link in `CHANGELOG.md` to point to commit `29ea264` instead of a non-existent `v0.1.0` tag.

### Changed
- Disclosed all files written outside Maxse's folders (`install.sh` launcher, `install.ps1` Start Menu shortcut, and opt-in login items) in `AGENTS.md` and `PRIVACY.md`, printed the launcher path and removal command in `install.sh`, and added an Uninstall section to `README.md`.
- Built the web tool `User-Agent` header dynamically from `maxse.__version__` in `src/maxse/tools/web.py`, and updated `PRIVACY.md` and `SECURITY.md` to match.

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
[0.1.0]: https://github.com/Jashu0105/maxse/tree/29ea264
