# Contributing to Project Decomposer

Thank you for your interest! Here's how to get started.

## Development Setup

```bash
git clone https://github.com/YOUR_USERNAME/project-decomposer.git
cd project-decomposer
pip install -e ".[dev]"
```

## Running Tests

```bash
pytest -v
```

## Code Style

We use `ruff` for linting and formatting:

```bash
ruff check .
ruff format .
```

## Type Checking

```bash
mypy core/ --ignore-missing-imports
```

## Submitting Changes

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/amazing-feature`
3. Make your changes + add tests
4. Ensure all checks pass: `pytest && ruff check . && mypy core/`
5. Open a Pull Request

## Reporting Issues

Please open an issue with:
- Your OS / Python version
- Steps to reproduce
- Expected vs actual behaviour
- `decomposer --version` output

## Feature Requests

We love ideas! Please open a Discussion first to gauge interest before implementing.
