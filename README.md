# Maxse

Maxse is a personal AI assistant for macOS (primary) and Windows 11 (native, no WSL). It runs on your machine and stores nothing about you. No prompts, history, file contents, screenshots, or task results are written to disk.

## Status: phase 1 of 4 (foundation)

**Works now:** the `maxse` command and its flags, console-only logging with redaction, settings from environment variables, the privacy test, and CI on macOS and Windows.

**Not yet:** Maxse can't run tasks. The agent, tools, and approval gate arrive in phase 2 and phase 3. The GUI, menu bar, tray, packaging, and install scripts arrive in phase 4.

## Try it

Requires Python 3.11 or newer.

macOS:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
maxse --version
```

Windows (PowerShell). If activation scripts are blocked, skip activation and call the venv Python directly:

```
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\maxse.exe --version
```

## Commands

- `maxse` opens a chat. Type a message and press Enter. Press Ctrl+D to quit. Messages are echoed for now.
- `maxse run "task"` accepts a task. The agent isn't built yet, so nothing runs.
- `--dry-run` plans without running actions. It works before or after a subcommand.
- `--verbose` shows INFO logs on stderr. User text in logs is always redacted.

## Settings

Settings come only from environment variables. Maxse never writes a config file.

| Variable | Default | Meaning |
| --- | --- | --- |
| `MAXSE_PROVIDER` | `ollama` | `ollama`, `anthropic`, or `openai-compatible` |
| `MAXSE_MODEL` | `llama3.2:3b` | Model name for the chosen provider |
| `MAXSE_STEP_LIMIT` | `25` | Maximum agent steps per task (1 to 500) |

## Compatibility

| Feature | macOS | Windows | Notes |
| --- | --- | --- | --- |
| `maxse` CLI: `--version`, `--dry-run`, `--verbose` | built | built | |
| Chat and `run` stubs | built | built | The agent arrives in phase 2 |
| Console-only logging with redaction | built | built | No log files |
| Privacy test: no files left behind | built | built | Runs in CI on both systems |
| Settings from environment variables | built | built | No config file |
| Agent loop, tool registry, approval gate | planned | planned | Phase 2 |
| Ollama and Anthropic providers | planned | planned | Phase 2 |
| Safety policy and guardrails | planned | planned | Phase 3 |
| Files, shell, apps, clipboard, notifications | planned | planned | Phase 3. Windows volume control may use a fallback |
| Desktop control (opt-in) | planned | planned | Phase 3. Windows can't control elevated windows unless Maxse is elevated |
| Browser, web, documents | planned | planned | Phase 4 |
| Local GUI, menu bar, tray, hotkeys | planned | planned | Phase 4 |
| Google Gmail and Calendar | planned | planned | Phase 4 |
| Outlook, Apple Calendar and Reminders | planned | planned | After phase 4 |
| Launch at login | planned | planned | Phase 4. Off by default |
| Installers and packaging | planned | planned | Phase 4 |

## Privacy and security

See [PRIVACY.md](PRIVACY.md) and [SECURITY.md](SECURITY.md).

## Development

```
pytest
ruff check .
ruff format --check .
mypy
```

Project rules are in [AGENTS.md](AGENTS.md).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Architecture reference: [OpenJarvis](https://github.com/open-jarvis/OpenJarvis).
