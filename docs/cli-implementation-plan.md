# TraceIQ CLI implementation plan

## Scope

Build a small, independently installable Typer CLI that calls `traceiq-core` for all
analysis. Keep terminal formatting in the CLI; consume `InvestigationReport` without
recomputing findings.

## Commands

- `traceiq inspect <file> [--json] [--persist] [--db PATH]`
- `traceiq compare <baseline> <candidate> [--key <column> ...] [--json] [--persist] [--db PATH]`
- `traceiq report <report-id> [--json] [--db PATH]`

Source commands create `DatasetSource` and `SourceInvestigationRequest`, then call
`run_investigation_from_sources`. Repeat `--key` for composite keys; each option maps to
an entry in `ComparisonOptions.key_columns`. Omitting keys selects keyless multiset
comparison. When persistence is requested, save through `ReportStore`; `report`
retrieves through the same store. Use the per-user
`%LOCALAPPDATA%\TraceIQ\reports.sqlite3` default on Windows, with `--db` as an
override. Persistence remains opt-in for inspect/compare; those commands do not open
or create a database unless `--persist` is given. `report` always opens the selected
database.

Use `report_to_json` for JSON output. Human output uses Rich tables/panels, with a
separate formatter module. Partial reports are printed and saved when requested before
returning code 3. Return 0 for complete success, 1 for operational failure, 2 for CLI
usage errors, and 3 for a partial investigation; document the exit codes.

## Smallest file scope

Create:

- `apps/cli/pyproject.toml` — `traceiq-cli` distribution, Typer/Rich/core dependencies,
  and `traceiq = "traceiq_cli.main:main"` console entry point.
- `apps/cli/src/traceiq_cli/__init__.py`
- `apps/cli/src/traceiq_cli/main.py` — Typer commands, request construction, persistence,
  and exit-code mapping only.
- `apps/cli/src/traceiq_cli/formatting.py` — Rich presentation of reports.
- `apps/cli/tests/test_cli.py` — command, output, persistence, and exit-code tests.

Modify:

- `apps/cli/README.md` — Windows CMD install/use examples and command/exit-code docs.
- Root `pyproject.toml` — include CLI tests and source in monorepo pytest/Ruff discovery.

Do not add API, frontend, or analysis code. Keep the existing core `cli` extra for
backward compatibility; the new CLI distribution declares its own runtime dependencies.

## Windows CMD examples

```cmd
traceiq inspect "C:\Data\orders.csv" --json
traceiq compare "C:\Data\old.csv" "C:\Data\new.csv" --key customer_id --key order_id --persist
traceiq report r-12345
```

## Progress log

- CLI implementation complete: command layer, Rich formatter, independently installable
  package metadata, tests, README, and root discovery configuration are in place.
- Local development install: `py -m pip install -e ".[dev,cli]" -e apps\cli`.
- Verification at the CLI milestone: full suite passed (134 tests); Ruff passed for the
  CLI, core, tests, and root configuration.
- Git status: committed as `917f2f5` (`feat(cli): add TraceIQ command line interface`)
  and pushed to `origin/main`.
