# TraceIQ CLI

The `traceiq` command is a small terminal interface over the independently installable
`traceiq-core` package. Analysis and report construction stay in the core; Rich is used
only to format completed reports for the terminal.

## Install

From a TraceIQ checkout on Windows, install the core and CLI packages in editable mode:

```cmd
py -m pip install -e . -e apps\cli
```

When the distributions are published, install the CLI package with
`py -m pip install traceiq-cli`; its declared dependency installs `traceiq-core`.

## Commands

```cmd
traceiq inspect "C:\Data\orders.csv"
traceiq inspect "C:\Data\orders.csv" --json
traceiq inspect "C:\Data\orders.csv" --persist
traceiq compare "C:\Data\old.csv" "C:\Data\new.csv" --key order_id --persist
traceiq compare "C:\Data\old.csv" "C:\Data\new.csv" --key account_id --key order_id
traceiq report r-12345
```

`inspect` profiles one CSV. `compare` profiles and compares two CSVs. Specify a
composite key by repeating `--key`; omitting it selects keyless multiset comparison.
`--json` prints the serialized core report. Human output summarizes profiles, stages,
findings, and their bounded evidence.

`inspect` and `compare` do not open or create the report database unless `--persist` is
given. `report` always reads from the database. The default database is
`%LOCALAPPDATA%\TraceIQ\reports.sqlite3`; pass `--db PATH` to choose another location.
Persisted report IDs are unique: attempting to save an existing ID reports an error and
does not replace the saved report.

## Exit codes

- `0`: investigation completed, or a saved report was retrieved successfully.
- `1`: operational failure, including invalid input files, database errors, or a report
  ID that does not exist.
- `2`: invalid command usage or arguments (Typer's usage-error status).
- `3`: investigation returned a partial report. The report is still printed and, when
  `--persist` is set, saved before the command exits with this status.
