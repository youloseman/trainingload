# Contributing

Thanks for your interest in improving `trainingload`! This is a small,
focused library — bug fixes, additional Strava column/format coverage, more
accurate sport-science models, and test coverage are all welcome.

## Development setup

```bash
git clone https://github.com/youloseman/trainingload
cd trainingload
python -m venv .venv && . .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Before opening a pull request

```bash
ruff check .      # lint
mypy              # type-check (config in pyproject.toml)
pytest            # tests
```

Please add or update tests for any behaviour change, and keep the public API
documented in `README.md` and `CHANGELOG.md`.

## Scope

The goal is a dependency-free toolkit for the *math and parsing* around
training load. Charting, storage, and web/API concerns intentionally live
outside this package so it stays easy to drop into any project.
