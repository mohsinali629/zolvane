# Contributing to Zolvane

Thank you for your interest in contributing! This document explains how to
set up a development environment and what we expect from contributions.

## Development setup

Python (3.10+):

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Frontend (Node 20+; only needed for frontend work):

```bash
cd frontend
npm install
```

## Before you open a pull request

Run the full local check suite and make sure everything passes:

```bash
ruff check src tests
ruff format --check src tests
mypy src
pytest
python -m build
```

```bash
cd frontend
npm run typecheck
npm test
npm run build
```

## Conventions

- **Commits:** [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat:`, `fix:`, `docs:`, `test:`, `chore:`, ...).
- **Python style:** Ruff (lint + format), type hints everywhere in `src/`,
  mypy must pass.
- **Tests:** new behaviour needs tests. Bug fixes need a regression test.
- **Public API changes** require an ADR in `docs/DECISIONS/` and a
  `CHANGELOG.md` entry under *Unreleased*.
- **No fake completion:** never claim something is implemented, tested or
  shipped unless it actually is. PR descriptions must state what was
  verified and how.

## Reporting issues

Use GitHub Issues. For security problems, do **not** open a public issue —
follow [SECURITY.md](SECURITY.md) instead.

## Code of conduct

All contributors are expected to follow our
[Code of Conduct](CODE_OF_CONDUCT.md).
