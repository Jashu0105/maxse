#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

find_python() {
  local candidate
  for candidate in python3.13 python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
      if "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
        command -v "$candidate"
        return 0
      fi
    fi
  done
  return 1
}

if ! PYTHON_BIN="$(find_python)"; then
  echo "Maxse requires Python 3.11 or newer. Install Python 3.11+ and try again." >&2
  exit 1
fi

HOME_DIR="${MAXSE_HOME:-$HOME/.local/share/maxse}"
BIN_DIR="${MAXSE_BIN:-$HOME/.local/bin}"

mkdir -p "$HOME_DIR" "$BIN_DIR"
"$PYTHON_BIN" -m venv "$HOME_DIR/venv"
"$HOME_DIR/venv/bin/python" -m pip install --no-cache-dir --upgrade pip -q
"$HOME_DIR/venv/bin/python" -m pip install --no-cache-dir "${SOURCE_DIR}[app,documents]" -q

cat > "$BIN_DIR/maxse" <<EOF
#!/usr/bin/env bash
exec "$HOME_DIR/venv/bin/maxse" "\$@"
EOF
chmod +x "$BIN_DIR/maxse"

"$BIN_DIR/maxse" --version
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
