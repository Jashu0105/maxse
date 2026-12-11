# Contributing to Maxse

Thank you for contributing to Maxse. Before writing code, read [AGENTS.md](AGENTS.md) — its privacy, logging, deletion, and code-standard rules apply to every change.

## Development setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,documents]"
```

## Checks before opening a pull request

Run the same checks that CI runs:

```bash
ruff check .
ruff format --check .
mypy
pytest
bandit -r src -q -ll
pip-audit
```

## Guidelines

- Include tests for every behavioral change. Tests must not make real network calls (except loopback tests bound strictly to `127.0.0.1`).
- Record significant design choices in [docs/DECISIONS.md](docs/DECISIONS.md).
- Add user-facing changes under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md).
- Keep commit messages short and imperative (for example, `Add Outlook calendar tool`).
- See [RELEASING.md](RELEASING.md) for the release process.
