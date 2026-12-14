# Contributing to ORBIT

Thanks for your interest in ORBIT. The project is being built incrementally; small, testable contributions are especially useful.

## Before opening an issue

- Search existing issues.
- Include your operating system, Python version, steps to reproduce, and relevant logs.
- Never publish passwords, API tokens, private keys, precise home addresses, or personal telemetry.

## Development setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Contribution principles

1. Keep hardware optional and behind interfaces.
2. Never make the application transmit by default.
3. Do not invent station coordinates, satellite data, or signal measurements.
4. Label simulated data clearly.
5. Add tests for calculations and safety-critical logic.
6. Keep network access explicit and configurable.
7. Document licensing and attribution for data sources.

## Pull requests

Describe the problem, solution, tests performed, and any hardware assumptions. For hardware-related changes, include wiring diagrams, voltage/current requirements, failure modes, and a safe manual override.

## Code style

Use type hints, clear names, focused modules, and Ruff-compatible formatting. Avoid adding dependencies without a clear reason.
