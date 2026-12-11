# Releasing Maxse

Maxse uses tagged releases (`vX.Y.Z`) matching [Keep a Changelog](CHANGELOG.md) and Semantic Versioning.

## Version locations

The version string must agree in all three places (enforced by `tests/test_release.py` and `tests/test_version.py`):

1. `pyproject.toml` (`project.version`)
2. `src/maxse/__init__.py` (`__version__`)
3. `packaging/windows/maxse.iss` (`AppVersion`)

## Release steps

1. Move entries from `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md) into a dated section `## [X.Y.Z] - YYYY-MM-DD`, and update the link references at the bottom.
2. Ensure all three version files match `X.Y.Z`.
3. Commit the changes to `main` and wait for the CI workflow to pass on macOS, Windows, and Ubuntu.
4. Run a dry-run release check locally:
   ```bash
   scripts/release.sh
   ```
   This verifies a clean working tree, checks `CHANGELOG.md`, runs `ruff`, `mypy`, and `pytest`, builds the wheel and sdist into `dist/`, extracts `dist/RELEASE_NOTES.md`, and creates the annotated tag `vX.Y.Z` locally.
5. Publish the release:
   ```bash
   scripts/release.sh --publish
   ```
   Pushing the `vX.Y.Z` tag triggers `.github/workflows/package.yml`, which builds `Maxse.dmg` and `MaxseSetup.exe`, attaches them alongside the Python wheel and sdist, and publishes the GitHub release.
6. Before the first release on a new platform, test the built packages (`Maxse.dmg` / `MaxseSetup.exe` and `install.sh` / `install.ps1`) on a real machine.
