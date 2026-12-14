"""Rich presentation for core investigation reports."""

from __future__ import annotations

import json
from typing import Any

from rich import box
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from traceiq.models import InvestigationReport


def render_report(report: InvestigationReport, console: Console | None = None) -> None:
    """Render an investigation report without deriving or changing analysis results."""
    output = console or Console()
    status_style = "green" if report.analysis_status.value == "complete" else "yellow"
    output.print(
        Panel(
            f"[bold]{report.operation.title()}[/bold] - "
            f"[{status_style}]{report.analysis_status.value}[/{status_style}]\n"
            f"Report ID: {escape(report.report_id)} - Created: {report.created_at.isoformat()}",
            title="TraceIQ investigation",
            expand=False,
        )
    )

    datasets = Table(title="Datasets", box=box.SIMPLE, show_lines=False)
    datasets.add_column("Name", style="bold")
    datasets.add_column("Dataset ID")
    datasets.add_column("SHA-256", overflow="fold")
    for dataset in report.datasets:
        digest = dataset.content_sha256 or f"{dataset.content_hash_status.value}"
        datasets.add_row(escape(dataset.name), escape(dataset.dataset_id), escape(digest))
    output.print(datasets)

    if report.stages:
        stages = Table(title="Investigation stages", box=box.SIMPLE)
        stages.add_column("Stage")
        stages.add_column("Dataset")
        stages.add_column("Status")
        stages.add_column("Details", overflow="fold")
        for stage in report.stages:
            style = {
                "completed": "green",
                "failed": "red",
                "skipped": "yellow",
            }.get(stage.status.value, "")
            stages.add_row(
                stage.stage.value,
                escape(stage.dataset_id) if stage.dataset_id else "-",
                f"[{style}]{stage.status.value}[/{style}]" if style else stage.status.value,
                escape(_join_details(stage.error_code, stage.message)),
            )
        output.print(stages)

    if report.summary.totals:
        totals = Table(title="Summary", box=box.SIMPLE)
        totals.add_column("Measure")
        totals.add_column("Count", justify="right")
        for name, count in report.summary.totals.items():
            totals.add_row(escape(_label(name)), _number(count))
        totals.add_row("Findings", str(report.summary.finding_count))
        output.print(totals)
    else:
        output.print(f"[bold]Findings:[/bold] {report.summary.finding_count}")

    if report.dataset_profiles:
        profiles = Table(title="Dataset profiles", box=box.SIMPLE, show_lines=False)
        profiles.add_column("Dataset ID")
        profiles.add_column("Rows", justify="right")
        profiles.add_column("Columns", justify="right")
        profiles.add_column("Duplicate rows", justify="right")
        for item in report.dataset_profiles:
            profile = item.profile
            profiles.add_row(
                escape(item.dataset_id),
                str(profile.row_count),
                str(profile.column_count),
                str(profile.duplicate_row_count),
            )
        output.print(profiles)

        for item in report.dataset_profiles:
            if not item.profile.columns:
                continue
            columns = Table(title=f"Columns: {escape(item.dataset_id)}", box=box.SIMPLE)
            columns.add_column("Column", style="bold")
            columns.add_column("Logical type")
            columns.add_column("Nulls", justify="right")
            columns.add_column("Null %", justify="right")
            columns.add_column("Distinct", justify="right")
            for column in item.profile.columns:
                columns.add_row(
                    escape(column.name),
                    column.logical_type.value,
                    str(column.null_count),
                    f"{column.null_percentage:.2f}%",
                    "-" if column.distinct_count is None else str(column.distinct_count),
                )
            output.print(columns)

    if report.findings:
        output.print("\n[bold]Findings[/bold]")
        for finding in report.findings:
            severity = finding.severity.value
            severity_style = {"info": "cyan", "warning": "yellow", "error": "red"}.get(
                severity, ""
            )
            heading = f"{finding.kind.value} - {severity.upper()}"
            if severity_style:
                heading = (
                    f"{finding.kind.value} - [{severity_style}]"
                    f"{severity.upper()}[/{severity_style}]"
                )
            body = [escape(finding.message)]
            if finding.affected_columns:
                body.append(f"Columns: {escape(', '.join(finding.affected_columns))}")
            body.append(f"Counts: {escape(_format_mapping(finding.counts))}")
            provenance = finding.provenance
            if provenance is not None:
                dataset_ids = [
                    item
                    for item in (
                        provenance.dataset_id,
                        provenance.baseline_dataset_id,
                        provenance.candidate_dataset_id,
                    )
                    if item is not None
                ]
                context = f"Stage: {provenance.stage.value}; method: {provenance.method}"
                if dataset_ids:
                    context += f"; datasets: {', '.join(dataset_ids)}"
                body.append(escape(context))
            if finding.evidence.details:
                body.append(f"Details: {escape(_format_mapping(finding.evidence.details))}")
            output.print(Panel("\n".join(body), title=heading, expand=False))
            for example in finding.evidence.examples:
                output.print(f"  [dim]Example:[/dim] {escape(_json(example))}")

    for warning in report.warnings:
        output.print(
            Panel(escape(warning), title="Warning", border_style="yellow", expand=False)
        )


def _join_details(*items: str | None) -> str:
    return " - ".join(item for item in items if item) or "-"


def _label(value: str) -> str:
    return value.replace("_", " ").capitalize()


def _number(value: int | float) -> str:
    return f"{value:,}" if isinstance(value, int) else f"{value:,.2f}".rstrip("0").rstrip(".")


def _format_mapping(values: dict[str, Any]) -> str:
    return ", ".join(f"{_label(key)}: {_json(value)}" for key, value in values.items())


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
