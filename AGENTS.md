# JobHunt Agent Guide

## Current project state

The Python collection domain and LinkedIn/Indeed/Naukri JobSpy adapters are implemented with deterministic tests. Frontend, AWS, Sheets, Antigravity, and calendar work remain separate approved gates.

## Required reading

- `ARCHITECTURE.md`: system boundaries, domain contracts, and implementation gates.
- `RULES.md`: architecture, coding, naming, testing, logging, and delivery rules.
- `apps/api/README.md`: local setup and quality commands.

## Backend workspace

- Package root: `apps/api/src/jobhunt_api`.
- Collection start guide: `apps/api/src/jobhunt_api/modules/collection/README.md`.
- Provider-independent contracts: `apps/api/src/jobhunt_api/modules/collection/contracts/`.
- Provider port: `apps/api/src/jobhunt_api/modules/collection/job_source.py`.
- LinkedIn entry point: `adapters/jobspy/linkedin/collector.py` within that module.
- Indeed entry point: `adapters/jobspy/indeed/collector.py` within that module.
- Naukri entry point: `adapters/jobspy/naukri/collector.py` within that module.
- Shared JobSpy integration: `adapters/jobspy/common/` within that module.
- Controlled three-source smoke runner: `smoke/runner.py`; manual entry: `apps/api/scripts/smoke_sources.py`.
- Tests: `apps/api/tests`; sanitized provider fixtures only.

## Local environment

Use the repository-root `.venv`, never the system Python for project dependencies. Install/update dependencies only in that isolated environment. See `apps/api/README.md` for commands. JobSpy is pinned to 1.4.1.

## Validation

From `apps/api`, using the root virtual environment's Python:

```powershell
python -m ruff format --check .
python -m ruff check .
python -m mypy
python -m pytest
```

## Constraints

- Keep domain modules free of JobSpy/pandas/AWS/Google dependencies.
- Do not add live scraping to normal tests.
- Do not make provider errors look like empty successful results.
- Keep provider payloads and secrets out of returned errors/logs.
- Update this file when established structure, commands, or workflows change.
