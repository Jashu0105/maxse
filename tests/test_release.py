"""Tests for version consistency across packaging and CHANGELOG."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import maxse

ROOT = Path(__file__).resolve().parents[1]


def test_version_agrees_across_files_and_changelog() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = pyproject["project"]["version"]
    assert version == maxse.__version__

    iss_text = (ROOT / "packaging" / "windows" / "maxse.iss").read_text(encoding="utf-8")
    assert f"AppVersion={version}" in iss_text

    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    pattern = re.compile(rf"^## \[{re.escape(version)}\] - \d{{4}}-\d{{2}}-\d{{2}}$", re.MULTILINE)
    assert pattern.search(changelog), f"CHANGELOG.md missing dated section for {version}"
    assert "releases/tag/v0.1.0" not in changelog


def test_installers_ci_and_docs_stay_aligned() -> None:
    ps1 = (ROOT / "install.ps1").read_text(encoding="utf-8")
    assert 'return ,@("python")' in ps1
    assert "$LASTEXITCODE -ne 0" in ps1

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["optional-dependencies"]["vision"] == ["pillow>=10.0"]

    sh = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert "Installed launcher:" in sh
    assert "To remove Maxse" in sh
    for flag in ("--with-voice", "--with-vision", "--with-desktop", "--with-browser", "--all"):
        assert flag in sh
    assert "playwright install chromium" in sh
    assert "/opt/homebrew/bin/python3.12" in sh

    build_sh = (ROOT / "packaging/macos/build_app.sh").read_text(encoding="utf-8")
    for flag in ("--with-voice", "--with-vision", "--with-desktop", "--with-browser", "--all"):
        assert flag in build_sh
    assert "playwright install chromium" in build_sh
    assert "/opt/homebrew/bin/python3.12" in build_sh

    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "ParseFile('install.ps1'" in ci

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "## Uninstall" in readme
