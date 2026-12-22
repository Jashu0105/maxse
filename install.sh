#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

WITH_VOICE=0
WITH_VISION=0
WITH_DESKTOP=0
WITH_BROWSER=0

usage() {
  cat <<EOF
Usage: ./install.sh [--with-voice] [--with-vision] [--with-desktop] [--with-browser] [--all]

Options:
  --with-voice    Install voice input dependencies (faster-whisper, sounddevice)
  --with-vision   Install local screen vision dependency (pillow)
  --with-desktop  Install desktop control dependencies (pyautogui)
  --with-browser  Install Playwright and download Chromium
  --all           Install voice, vision, desktop, and browser extras (plus Chromium)
  -h, --help      Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --with-voice)
      WITH_VOICE=1
      ;;
    --with-vision)
      WITH_VISION=1
      ;;
    --with-desktop)
      WITH_DESKTOP=1
      ;;
    --with-browser)
      WITH_BROWSER=1
      ;;
    --all)
      WITH_VOICE=1
      WITH_VISION=1
      WITH_DESKTOP=1
      WITH_BROWSER=1
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

check_python_version() {
  "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1
}

python_major_minor() {
  "$1" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")'
}

resolve_cmd() {
  local candidate="$1"
  if [[ "$candidate" == */* ]]; then
    if [[ -x "$candidate" ]]; then
      printf '%s\n' "$candidate"
    fi
  else
    command -v "$candidate" 2>/dev/null || true
  fi
}

find_python() {
  local candidate resolved
  for candidate in \
    python3.12 \
    /opt/homebrew/bin/python3.12 \
    /usr/local/bin/python3.12 \
    python3.13 \
    python3.11 \
    python3
  do
    resolved="$(resolve_cmd "$candidate")"
    if [[ -n "$resolved" ]] && check_python_version "$resolved"; then
      printf '%s\n' "$resolved"
      return 0
    fi
  done
  return 1
}

if ! PYTHON_BIN="$(find_python)"; then
  echo "Maxse requires Python 3.11 or newer. Install Python 3.11+ and try again." >&2
  exit 1
fi

PY_VERSION="$(python_major_minor "$PYTHON_BIN")"
if "$PYTHON_BIN" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 14) else 1)'; then
  echo "Warning: Python 3.12 was not found; using Python $PY_VERSION ($PYTHON_BIN)." >&2
  echo "If optional packages (such as voice/faster-whisper/av) fail to build from source," >&2
  echo "install Python 3.12 (e.g. 'brew install python@3.12') and re-run ./install.sh." >&2
fi

EXTRAS="app,documents"
if [[ "$WITH_VOICE" -eq 1 ]]; then
  EXTRAS="${EXTRAS},voice"
fi
if [[ "$WITH_VISION" -eq 1 ]]; then
  EXTRAS="${EXTRAS},vision"
fi
if [[ "$WITH_DESKTOP" -eq 1 ]]; then
  EXTRAS="${EXTRAS},desktop"
fi
if [[ "$WITH_BROWSER" -eq 1 ]]; then
  EXTRAS="${EXTRAS},browser"
fi

HOME_DIR="${MAXSE_HOME:-$HOME/.local/share/maxse}"
BIN_DIR="${MAXSE_BIN:-$HOME/.local/bin}"

mkdir -p "$HOME_DIR" "$BIN_DIR"
VENV_ARGS=()
if [[ -x "$HOME_DIR/venv/bin/python" ]]; then
  EXISTING_PY_VERSION="$(python_major_minor "$HOME_DIR/venv/bin/python")"
  if [[ "$EXISTING_PY_VERSION" != "$PY_VERSION" ]]; then
    echo "Recreating $HOME_DIR/venv with Python $PY_VERSION (was $EXISTING_PY_VERSION)..."
    VENV_ARGS=(--clear)
  fi
fi

"$PYTHON_BIN" -m venv "${VENV_ARGS[@]+"${VENV_ARGS[@]}"}" "$HOME_DIR/venv"
"$HOME_DIR/venv/bin/python" -m pip install --no-cache-dir --upgrade pip -q
"$HOME_DIR/venv/bin/python" -m pip install --no-cache-dir "${SOURCE_DIR}[${EXTRAS}]" -q

if [[ "$WITH_BROWSER" -eq 1 ]]; then
  "$HOME_DIR/venv/bin/python" -m playwright install chromium
fi

cat > "$BIN_DIR/maxse" <<EOF
#!/usr/bin/env bash
exec "$HOME_DIR/venv/bin/maxse" "\$@"
EOF
chmod +x "$BIN_DIR/maxse"

"$BIN_DIR/maxse" --version
echo "Installed extras: $EXTRAS (Python $PY_VERSION)"
echo "Installed launcher: $BIN_DIR/maxse"
echo "To remove Maxse, delete '$HOME_DIR' and '$BIN_DIR/maxse'."

case ":${PATH}:" in
  *":${BIN_DIR}:"*)
    echo "maxse is ready on your PATH."
    ;;
  *)
    echo "Add $BIN_DIR to your PATH to run 'maxse' from any terminal."
    ;;
esac

if command -v ollama >/dev/null 2>&1; then
  echo "Ollama is installed. Pull the default model if needed: ollama pull llama3.2:3b"
else
  echo "Ollama was not found. Install it from https://ollama.com, then run: ollama pull llama3.2:3b"
fi

echo "macOS permissions guide: $SOURCE_DIR/docs/macos-permissions.md"
