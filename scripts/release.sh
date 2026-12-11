#!/usr/bin/env bash
set -euo pipefail

PUBLISH=false
if [[ $# -gt 1 ]]; then
  echo "Usage: $0 [--publish]" >&2
  exit 2
elif [[ $# -eq 1 ]]; then
  if [[ "$1" == "--publish" ]]; then
    PUBLISH=true
  else
    echo "Unknown option: $1" >&2
    echo "Usage: $0 [--publish]" >&2
    exit 2
  fi
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="python3"
if [[ -z "${VIRTUAL_ENV:-}" && -x "$ROOT/.venv/bin/python" ]]; then
  PYTHON="$ROOT/.venv/bin/python"
fi

VERSION="$("$PYTHON" -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')"
TAG="v${VERSION}"

if [[ -n "$(git status --porcelain)" ]]; then
  echo "Working tree is not clean. Commit or stash changes first." >&2
  exit 1
fi

if ! grep -qE "^## \[${VERSION}\] - " CHANGELOG.md; then
  echo "CHANGELOG.md has no dated section for ${VERSION} (expected '## [${VERSION}] - YYYY-MM-DD')." >&2
  exit 1
fi

"$PYTHON" -m ruff check .
"$PYTHON" -m ruff format --check .
"$PYTHON" -m mypy
"$PYTHON" -m pytest -q

rm -rf dist
"$PYTHON" -m build --outdir dist

awk -v ver="$VERSION" '
  $0 ~ "^## \\[" ver "\\] - " { in_sec = 1; print; next }
  in_sec && /^## \[/ { exit }
  in_sec && /^\[.*\]: https?:\/\// { exit }
  in_sec { print }
' CHANGELOG.md > dist/RELEASE_NOTES.md

HEAD_SHA="$(git rev-parse HEAD)"
if git rev-parse -q --verify "refs/tags/${TAG}" >/dev/null 2>&1; then
  TAG_SHA="$(git rev-list -n 1 "${TAG}")"
  if [[ "$TAG_SHA" != "$HEAD_SHA" ]]; then
    echo "Tag ${TAG} already exists and does not point to HEAD." >&2
    exit 1
  fi
  echo "Keeping existing tag ${TAG} at HEAD."
else
  git tag -a "$TAG" -m "Maxse ${VERSION}"
  echo "Created tag ${TAG}."
fi

BRANCH="$(git rev-parse --abbrev-ref HEAD)"
if [[ "$PUBLISH" == "true" ]]; then
  git push origin "$BRANCH" "$TAG"
else
  echo "Dry run complete. Nothing was pushed."
  echo "To publish, run: scripts/release.sh --publish"
fi
