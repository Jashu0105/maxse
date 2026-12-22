# Maxse

Maxse is a local-first personal AI assistant for macOS (primary) and Windows 11 (native, no WSL). It runs on your own machine and stores no user data on disk. Prompts, responses, conversation history, file contents, clipboard contents, API keys, OAuth tokens, and task results stay in memory only and disappear when Maxse exits.

## Status: 0.2.1

**Works now:**
- Stateless in-memory agent loop with streaming text, cooperative cancellation, step limits, and `--dry-run` planning
- Providers: local **Ollama** (default, with missing-model pull prompt), **Anthropic**, and **OpenAI-compatible** servers
- Risk-tiered approval gate (`read`, `write` once per task, `destructive`, `external`, `system`, plus `sensitive` reads)
- Sandboxed file tools (`list_folder`, `search_names`, `search_text`, `read_file`, `create_file`, `move_item`, `copy_item`, `rename_item`, `zip_folder`, `unzip_archive` with zip-slip protection, and `delete_item` via OS Trash / Recycle Bin)
- Document reader (`.txt`, `.md`, `.csv`, `.tsv`, `.json`, `.log`, `.pdf`, `.docx`, `.xlsx`, `.xlsm`, and OCR images via `tesseract`)
- Shell command runner with dangerous-command blocklist, timeout, and process-group kill
- System tools (`open_target`, `list_running_apps`, `set_volume` on macOS, `notify`, `read_clipboard`, `write_clipboard`)
- Opt-in desktop control (`click`, `type_text`, off by default)
- Web search (`DuckDuckGo HTML`), `robots.txt`-respecting page fetcher, and ephemeral Chromium browser tools via Playwright
- Google Gmail & Calendar connector (in chat and in the local browser UI)
- Microsoft Outlook Mail & Calendar connector (in chat and in the local browser UI)
- Local-only web interface (`maxse gui`) protected by a per-launch token and strict CSP, with Google/Outlook sign-in, voice/live voice, spoken replies, and screen vision status
- Native macOS menu bar app (`maxse menubar`), Windows system tray app (`maxse tray`) with global hotkeys, and opt-in start-at-login (`maxse login on|off|status`)
- One-step user installers (`install.sh`, `install.ps1`) and standalone app packaging (`Maxse.dmg`, `MaxseSetup.exe`), including `--with-vision`
- Local voice input: push-to-talk (`/voice`, Enter to start/stop, transcript confirmation before sending) and hands-free VAD continuous listening (`/voice live`, stop phrases or Ctrl+C), with audio kept in memory only and `pip install -e ".[voice]"`
- Spoken replies on macOS (`say`) and Windows (PowerShell `System.Speech.Synthesis.SpeechSynthesizer` via `MAXSE_SPEAK_TEXT`, zero script interpolation), toggled with `/speak on` / `/speak off` (off by default) or the web UI toggle
- Opt-in local-only screen vision (`describe_screen` with `pip install -e ".[vision]"` and optional `MAXSE_VISION_MODEL`): in-memory PNG capture sent only to loopback Ollama or loopback OpenAI-compatible servers (`127.0.0.1` or `::1`), refused for cloud/non-loopback providers

**Not yet:**
- Hold-to-talk voice input (needs a system-wide hotkey)
- Spoken replies on Linux / other OSes
- Global hotkeys on macOS (use the menu bar items)
- Apple Calendar / Reminders integration
- Exact output volume control on Windows (use keyboard volume keys)
- macOS code signing and notarization (see [docs/macos-permissions.md](docs/macos-permissions.md))

## Install for everyday use

- **macOS / Linux:** run `./install.sh` (installs into `~/.local/share/maxse` and links `~/.local/bin/maxse`, no `sudo` needed). Optional flags: `--with-voice`, `--with-vision`, `--with-desktop`, `--with-browser`, `--all`.
- **Windows 11:** run `powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1` (installs into `%LOCALAPPDATA%\Maxse` and adds a Start Menu shortcut, no administrator rights needed).
- **Standalone installers:** build with [packaging/macos/build_app.sh](packaging/macos/build_app.sh) (`dist/Maxse.dmg`) or [packaging/windows/build_app.ps1](packaging/windows/build_app.ps1) (`dist/MaxseSetup.exe`).

Setup guides: [docs/macos-permissions.md](docs/macos-permissions.md), [docs/google-setup.md](docs/google-setup.md), [docs/outlook-setup.md](docs/outlook-setup.md).

## Uninstall

- **macOS and Linux (`install.sh`):**
  ```bash
  maxse login off   # removes ~/Library/LaunchAgents/com.maxse.agent.plist on macOS
  rm -rf "${MAXSE_HOME:-$HOME/.local/share/maxse}" "${MAXSE_BIN:-$HOME/.local/bin}/maxse"
  ```
  If you installed `Maxse.app` from `Maxse.dmg`, move `Maxse.app` from Applications to the Trash after turning launch-at-login off.
- **Windows (`install.ps1`):**
  ```powershell
  & "$env:LOCALAPPDATA\Maxse\venv\Scripts\maxse.exe" login off
  Remove-Item -Recurse -Force (Join-Path $env:LOCALAPPDATA "Maxse")
  Remove-Item -Force (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Maxse.lnk")
  ```
  If you set `$env:MAXSE_HOME` during installation, delete that folder instead of `$env:LOCALAPPDATA\Maxse`. If you installed via `MaxseSetup.exe`, use **Uninstall Maxse** from the Start Menu or Windows Settings.

## Try it (developers)

Requires Python 3.11 or newer.

macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,documents]"
maxse --version
```

Windows (PowerShell):

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev,documents]"
.venv\Scripts\maxse.exe --version
```

## Models

By default Maxse connects to local **Ollama** at `http://127.0.0.1:11434` using `llama3.2:3b`. You can switch providers with environment variables or `--provider`:

- **Ollama (default):** `MAXSE_PROVIDER=ollama`, optional `MAXSE_MODEL` (default `llama3.2:3b`), optional `MAXSE_OLLAMA_URL`
- **Anthropic (cloud):** `MAXSE_PROVIDER=anthropic`, optional `MAXSE_MODEL` (default `claude-sonnet-5-5`), `ANTHROPIC_API_KEY` (or hidden prompt once per session)
- **OpenAI-compatible (local or cloud):** `MAXSE_PROVIDER=openai-compatible`, required `MAXSE_OPENAI_BASE_URL` and `MAXSE_MODEL`, optional `MAXSE_OPENAI_API_KEY`

## Commands

- `maxse` — start interactive chat (`maxse>`). Supports `/help`, `/allow FOLDER`, `/desktop on|off`, `/voice`, `/voice live`, `/speak on|off`, `/google signin|signout`, `/outlook signin|signout`. Ctrl+C cancels a running task, sign-in, recording, live voice loop, or spoken reply; Ctrl+D exits.
- `maxse run "TASK"` — run a single task and exit.
- `maxse gui` — start the local web interface on `127.0.0.1`, print its tokenized URL, and open a browser.
- `maxse menubar` — start the macOS menu bar app.
- `maxse tray` — start the Windows system tray app with global hotkeys.
- `maxse login on|off|status` — turn launch-at-login on, off, or check status.
- Shared flags (accepted before or after subcommands): `--verbose`, `--dry-run`, `--provider {ollama,anthropic,openai-compatible}`.
- Session folder allowance (before subcommand, repeatable): `--allow PATH`.
- `maxse --version` — print `maxse 0.2.1`.

## Settings

Settings come only from environment variables. Maxse never writes a config file.

| Variable | Default | Meaning |
| --- | --- | --- |
| `MAXSE_PROVIDER` | `ollama` | `ollama`, `anthropic`, or `openai-compatible` |
| `MAXSE_MODEL` | `llama3.2:3b` (ollama), `claude-sonnet-5-5` (anthropic), required for `openai-compatible` | Model identifier |
| `MAXSE_STEP_LIMIT` | `25` | Maximum agent steps per task (`1` to `500`) |
| `MAXSE_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama server base URL |
| `MAXSE_OPENAI_BASE_URL` | none (required for `openai-compatible`) | OpenAI-compatible API base URL |
| `MAXSE_OPENAI_API_KEY` | none | Optional Bearer token for OpenAI-compatible servers |
| `ANTHROPIC_API_KEY` | prompted if unset | Anthropic API key (held in memory only) |
| `MAXSE_DESKTOP_CONTROL` | off | `1`, `true`, `yes`, or `on` enables desktop mouse/keyboard control |
| `MAXSE_HOME` | `~/.local/share/maxse` | Base folder for optional downloaded speech models (`$MAXSE_HOME/models`), created only after download consent |
| `MAXSE_VOICE_MODEL` | `base` | `faster-whisper` model name for `/voice` and `/voice live` |
| `MAXSE_VOICE_LANGUAGE` | auto-detect | Optional language code for voice transcription |
| `MAXSE_VOICE_SILENCE_THRESHOLD` | `0.015` | Float32 RMS energy threshold for `/voice live` VAD |
| `MAXSE_VOICE_SILENCE_SECONDS` | `1.2` | Trailing silence duration (seconds) before ending a `/voice live` utterance |
| `MAXSE_VOICE_MAX_SECONDS` | `30.0` | Maximum duration (seconds) of a single `/voice live` utterance |
| `MAXSE_VISION_MODEL` | active `MAXSE_MODEL` | Optional loopback vision model override used by `describe_screen` |
| `MAXSE_GOOGLE_CLIENT_ID` | none | Google OAuth Desktop app client ID |
| `MAXSE_GOOGLE_CLIENT_SECRET` | none | Optional Google OAuth client secret |
| `MAXSE_MICROSOFT_CLIENT_ID` | none | Microsoft Entra public client application ID |
| `MAXSE_HOTKEY_OPEN` | `ctrl+alt+m` | Windows tray global hotkey to open Maxse |
| `MAXSE_HOTKEY_STOP` | `ctrl+alt+s` | Windows tray global hotkey to stop the active task |

## Compatibility

| Feature | macOS | Windows | Notes |
| --- | --- | --- | --- |
| CLI (`run`, chat, `--dry-run`, `--verbose`) | built | built | |
| Providers (Ollama, Anthropic, OpenAI-compatible) | built | built | |
| Sandboxed file tools & Trash / Recycle Bin | built | built | Finder + `~/.Trash` fallback on macOS; `SHFileOperationW` on Windows |
| Shell runner with blocklist & tree kill | built | built | `zsh -c` on macOS; `powershell.exe` on Windows |
| Open apps/URLs, list apps, notify, clipboard | built | built | AppleScript / `open` / `pbcopy` on macOS; `os.startfile` / PowerShell on Windows |
| Exact output volume (`set_volume`) | built | gap | Windows reports a clear message to use keyboard volume keys |
| Desktop control (`click`, `type_text`) | built | built | Off by default; Windows cannot automate elevated windows unless elevated |
| Web search, page fetch, Playwright browser | built | built | Fresh browser context per task |
| Document reader (PDF, Word, Excel, OCR images) | built | built | Needs `maxse[documents]` and `tesseract` for images |
| Google Gmail & Calendar (chat + web UI) | built | built | Per-session in-memory OAuth PKCE |
| Microsoft Outlook Mail & Calendar (chat + web UI) | built | built | Per-session in-memory OAuth PKCE |
| Local web interface (`maxse gui`) | built | built | Loopback `127.0.0.1` with per-launch token |
| Menu bar / System tray | built | built | `rumps` on macOS; `pystray` + `Pillow` on Windows |
| Global hotkeys | gap | built | Windows `RegisterHotKey`; macOS uses the menu bar |
| Voice input (`/voice`, `/voice live`) | built | built | Optional `maxse[voice]` extra; audio stays in memory only; approvals stay typed / click-only |
| Spoken replies (`/speak on\|off`) | built | built | macOS `say`; Windows PowerShell `SpeechSynthesizer` (`MAXSE_SPEAK_TEXT`); off by default |
| Screen vision (`describe_screen`) | built | built | Optional `maxse[vision]` extra; in-memory PNG; loopback-only (`127.0.0.1` / `::1`) per Decision D2 |
| Launch at login (`maxse login`) | built | built | LaunchAgent plist on macOS; `HKCU` Run key on Windows |
| Apple Calendar | planned | planned | Not built yet |
| Code signing & notarization | gap | gap | Unsigned bundles in 0.2.0 |

## Privacy and security

See [PRIVACY.md](PRIVACY.md) and [SECURITY.md](SECURITY.md).

## Development

```bash
ruff check .
ruff format --check .
mypy
pytest
bandit -r src -q -ll
pip-audit
python -m build --outdir dist
```

Project rules are in [AGENTS.md](AGENTS.md).

## Contributing and releases

See [CONTRIBUTING.md](CONTRIBUTING.md), [RELEASING.md](RELEASING.md), and [CHANGELOG.md](CHANGELOG.md).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Architecture reference: [OpenJarvis](https://github.com/open-jarvis/OpenJarvis).
