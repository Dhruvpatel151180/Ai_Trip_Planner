# Ai_Trip_Planner

## Development

This is a standard, installable Python project. The test command is `pytest`.

### Install dependencies

Using a virtual environment and pip:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[test]"
```

Or with [uv](https://docs.astral.sh/uv/):

```bash
uv pip install -e ".[test]"
```

### Run the test suite

From the repo root:

```bash
pytest
```

This collects and runs the tests under `tests/`.
