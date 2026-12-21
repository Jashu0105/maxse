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


def test_installers_ci_and_uninstall_docs_stay_aligned() -> None:
    ps1 = (ROOT / "install.ps1").read_text(encoding="utf-8")
    assert 'return ,@("python")' in ps1
    assert "$LASTEXITCODE -ne 0" in ps1

    sh = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert "Installed launcher:" in sh
    assert "To remove Maxse" in sh

    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "ParseFile('install.ps1'" in ci

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "## Uninstall" in readme
