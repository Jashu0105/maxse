# Privacy

Maxse stores no user data.

## What Maxse stores

Nothing. Prompts, responses, conversation history, file contents, screenshots, screen frames, clipboard contents, voice audio, voice transcripts, API keys, OAuth tokens, and task results exist only in memory while Maxse runs, and are cleared when the process exits. Screen capture PNG bytes are discarded immediately after the single local vision call and never enter conversation history. Maxse writes no log files, no config files, and no cache. The optional speech-to-text model weights are downloaded into `MAXSE_HOME` (default `~/.local/share/maxse/models`) only after you confirm the download prompt.

## What Maxse and its installers write outside Maxse's folders

Maxse itself writes nothing outside its own install folder unless you opt into launch-at-login. The full list of items written outside Maxse's own folders is:

- **`install.sh`:** writes a launcher script at `$MAXSE_BIN/maxse` (default `~/.local/bin/maxse`).
- **`install.ps1`:** writes the Start Menu shortcut `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Maxse.lnk`.
- **The login item, only when the user turns it on** (`maxse login on` or the menu/tray **Start at login** item; turning it off removes what was written):
  - **macOS:** `~/Library/LaunchAgents/com.maxse.agent.plist`
  - **Windows:** `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` value `Maxse`

## Network destinations

Every network destination Maxse can contact is listed below. No telemetry, analytics, crash reports, or update checks are ever sent.

| Destination | When it is contacted | What is sent |
| --- | --- | --- |
| Local Ollama (`127.0.0.1:11434` or `MAXSE_OLLAMA_URL`) | Default local model runs | Conversation turns and tool results |
| Ollama model registry (via local Ollama) | Only when the user confirms a missing model download | Model name (`ollama pull`) |
| `api.anthropic.com` | Only when `MAXSE_PROVIDER=anthropic` (or `--provider anthropic`) is chosen | Conversation turns and approved tool outputs |
| `MAXSE_OPENAI_BASE_URL` | Only when `MAXSE_PROVIDER=openai-compatible` is chosen | Conversation turns and approved tool outputs |
| `html.duckduckgo.com` | Only when the user approves a `web_search` tool call | Search query string |
| User-approved websites (`http`/`https`) | Only when the user approves `fetch_page` (checks `robots.txt` first) or `open_url` | Standard HTTP request with `User-Agent: Maxse/<version> (personal assistant; respects robots.txt)` |
| Playwright browser download | Once, only when the user manually runs `python -m playwright install chromium` | Browser binary download |
| Local web interface (`127.0.0.1` only) | When `maxse gui`, `menubar`, or `tray` is running | Local loopback UI and API protected by a per-launch token |
| `accounts.google.com` & `oauth2.googleapis.com` | Only when the user runs Google sign-in | OAuth 2.0 + PKCE authorization and token exchange |
| `gmail.googleapis.com` | Only when signed in and the user approves Gmail search, read, or send | Approved search query, message ID, or outgoing email |
| `www.googleapis.com/calendar/v3` | Only when signed in and the user approves reading calendar events | Time window query |
| `login.microsoftonline.com` & `graph.microsoft.com` | Only when the user runs Outlook sign-in (chat or web UI) and approves Outlook mail or calendar tools | OAuth 2.0 + PKCE flow and approved mail/calendar requests |
| PyPI (`pypi.org` / `files.pythonhosted.org`) | Only during installation (`pip` / `install.sh` / `install.ps1`) | Package downloads |
| Microphone (local device) | Local only, while recording during `/voice` (between two Enter presses), `/voice live` (VAD loop), or web UI voice controls | Nothing sent over the network; raw audio stays in memory only, is transcribed locally, and is discarded |
| Speech model host (`huggingface.co` via `faster-whisper`) | Once, only after the user confirms the speech model download prompt | Model name download into `MAXSE_HOME` (default `~/.local/share/maxse/models`); no audio or transcripts are ever sent |
| macOS `say` / Windows PowerShell `SpeechSynthesizer` (local system command) | Local only, when `/speak on` or web UI **Speak replies** is active (or during `/voice live` on supported OSes) | Reply text passed locally with `shell=False` (single argument on macOS; `MAXSE_SPEAK_TEXT` environment variable on Windows, never interpolated into the script); nothing sent over the network |
| Local display (`PIL.ImageGrab`, optional `maxse[vision]`) | Local only, when the user approves `describe_screen` and the active provider is loopback (`127.0.0.1` or `::1`) | Nothing sent to cloud providers; PNG bytes stay in memory only, are discarded in `finally`, and only text descriptions return to conversation history |

Clipboard contents, email bodies, file contents, and web results are sent to the chosen model only after the corresponding tool runs (with per-action approval for sensitive reads, writes, external calls, destructive actions, and system actions). Screen frames are never sent to cloud or non-loopback providers. Trash and Recycle Bin moves are strictly local.

## How this is checked

`tests/privacy/test_no_user_data_on_disk.py` runs Maxse subprocesses (including a verbose run with a secret task string and a scripted agent session) with home, temp, and XDG directories pointed at an empty sandbox, and fails if any file is left behind or if user text appears in logs.
