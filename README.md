# Ai_Trip_Planner

## Diagnostics / health check

`diagnostics/` is a modular health-check utility that verifies runtime
prerequisites for the Trip Planner. Each check is a discrete,
independently-callable function returning a structured `CheckResult`
(`name`, `ok`, `detail`):

- `check_env_var(var_name, env=...)` — environment-variable presence
- `check_api_key(key_name, env=...)` — API-key availability
- `check_network(url, opener=..., timeout=...)` — external-service connectivity
- `check_dependency(module_name, importer=...)` — required-dependency importability

`run_all_checks(checks=None)` runs a set of checks (the production
`default_checks()` when omitted) and returns a `Summary` exposing
`all_ok` and the `failed` list (each failure identifiable by check name).

```python
from diagnostics import run_all_checks

summary = run_all_checks()
if not summary.all_ok:
    for result in summary.failed:
        print(f"FAIL {result.name}: {result.detail}")
```

## Running tests

```bash
pytest
```
