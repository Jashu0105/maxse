#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

python3 -m pip install --upgrade pip pyinstaller
python3 -m pip install ".[app,documents]"

rm -rf build dist

PYINSTALLER_ARGS=(
  --noconfirm
  --windowed
  --name Maxse
  --osx-bundle-identifier com.maxse.app
  --collect-data maxse
  --collect-submodules maxse
)

if [[ -n "${MAXSE_TARGET_ARCH:-}" ]]; then
  PYINSTALLER_ARGS+=(--target-arch "$MAXSE_TARGET_ARCH")
fi

python3 -m PyInstaller "${PYINSTALLER_ARGS[@]}" packaging/launcher.py

hdiutil create -volname Maxse -srcfolder dist/Maxse.app -ov -format UDZO dist/Maxse.dmg

echo "Built dist/Maxse.app and dist/Maxse.dmg (unsigned; see docs/macos-permissions.md)."
