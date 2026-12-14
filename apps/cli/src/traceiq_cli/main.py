"""Command line interface for TraceIQ investigations."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Literal, NoReturn

import typer
from rich.console import Console

from traceiq import ComparisonOptions, DatasetSource, SourceInvestigationRequest
from traceiq.models import InvestigationReport
from traceiq.reporting.assembly import run_investigation_from_sources
from traceiq.reporting.json import report_to_json
from traceiq.storage.reports import ReportStore, ReportStoreError
from traceiq_cli.formatting import render_report

app = typer.Typer(help="Inspect and compare CSV datasets with TraceIQ.", no_args_is_help=True)
stdout = Console()
stderr = Console(stderr=True)


def _default_database_path() -> Path:
    """Return the per-user report database path for the current platform."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "TraceIQ" / "reports.sqlite3"


def _database_path(override: Path | None) -> Path:
    return override if override is not None else _default_database_path()


def _emit_report(report: InvestigationReport, *, as_json: bool) -> None:
    if as_json:
        stdout.print(report_to_json(report), markup=False)
    else:
        render_report(report, console=stdout)


def _finish_report(
    report: InvestigationReport, *, as_json: bool, persist: bool, db: Path | None
) -> None:
    _emit_report(report, as_json=as_json)
    if persist:
        ReportStore(_database_path(db)).save(report)
        if not as_json:
            stdout.print(f"Saved report [bold]{report.report_id}[/bold].")
    if report.analysis_status.value == "partial":
        raise typer.Exit(code=3)


def _report_from_sources(
    operation: Literal["inspect", "compare"],
    paths: tuple[Path, ...],
    key_columns: list[str] | None,
) -> InvestigationReport:
    sources = tuple(DatasetSource(path=path) for path in paths)
    request = SourceInvestigationRequest(
        operation=operation,
        datasets=sources,
        comparison_options=ComparisonOptions(key_columns=tuple(key_columns or ())),
    )
    return run_investigation_from_sources(request)


def _operational_error(error: Exception) -> NoReturn:
    stderr.print(f"Error: {error}", style="bold red")
    raise typer.Exit(code=1)


@app.command()
def inspect(
    file: Annotated[Path, typer.Argument(help="CSV file to inspect.")],
    json_output: Annotated[bool, typer.Option("--json", help="Print the report as JSON.")] = False,
    persist: Annotated[
        bool, typer.Option(help="Save the report in the local report database.")
    ] = False,
    db: Annotated[Path | None, typer.Option("--db", help="SQLite report database path.")] = None,
) -> None:
    """Profile a CSV file and report its data quality findings."""
    try:
        report = _report_from_sources("inspect", (file,), None)
        _finish_report(report, as_json=json_output, persist=persist, db=db)
    except typer.Exit:
        raise
    except (OSError, ValueError, ReportStoreError) as error:
        _operational_error(error)


@app.command()
def compare(
    baseline: Annotated[Path, typer.Argument(help="Baseline CSV file.")],
    candidate: Annotated[Path, typer.Argument(help="Candidate CSV file.")],
    key: Annotated[
        list[str] | None,
        typer.Option("--key", help="Comparison key column; repeat for a composite key."),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json", help="Print the report as JSON.")] = False,
    persist: Annotated[
        bool, typer.Option(help="Save the report in the local report database.")
    ] = False,
    db: Annotated[Path | None, typer.Option("--db", help="SQLite report database path.")] = None,
) -> None:
    """Compare two CSV files by key, or as keyless multisets."""
    try:
        report = _report_from_sources("compare", (baseline, candidate), key)
        _finish_report(report, as_json=json_output, persist=persist, db=db)
    except typer.Exit:
        raise
    except (OSError, ValueError, ReportStoreError) as error:
        _operational_error(error)


@app.command()
def report(
    report_id: Annotated[str, typer.Argument(help="Exact report ID to retrieve.")],
    json_output: Annotated[bool, typer.Option("--json", help="Print the report as JSON.")] = False,
    db: Annotated[Path | None, typer.Option("--db", help="SQLite report database path.")] = None,
) -> None:
    """Retrieve a previously saved report."""
    try:
        saved_report = ReportStore(_database_path(db)).get(report_id)
        _emit_report(saved_report, as_json=json_output)
        if saved_report.analysis_status.value == "partial":
            raise typer.Exit(code=3)
    except typer.Exit:
        raise
    except (OSError, ValueError, ReportStoreError) as error:
        _operational_error(error)


def main() -> None:
    """Run the TraceIQ CLI."""
    try:
        app()
    except KeyboardInterrupt:
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
