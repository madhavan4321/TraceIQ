"""Command-level tests for the TraceIQ CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from traceiq import DatasetSource, SourceInvestigationRequest
from traceiq.models import AnalysisStageResult, AnalysisStageStatus, InvestigationStatus
from traceiq.reporting.assembly import run_investigation_from_sources
from traceiq.storage.reports import DuplicateReportIdError
from traceiq_cli import main as cli_main

runner = CliRunner()


@pytest.fixture
def csv_pair(tmp_path: Path) -> tuple[Path, Path]:
    baseline = tmp_path / "baseline.csv"
    candidate = tmp_path / "candidate.csv"
    baseline.write_text("account_id,order_id,amount\nA,1,10\nA,2,20\n", encoding="utf-8")
    candidate.write_text("account_id,order_id,amount\nA,1,11\nA,3,30\n", encoding="utf-8")
    return baseline, candidate


def _report(csv_pair: tuple[Path, Path]):
    baseline, candidate = csv_pair
    return run_investigation_from_sources(
        SourceInvestigationRequest(
            operation="compare",
            datasets=(DatasetSource(path=baseline), DatasetSource(path=candidate)),
        )
    )


def test_inspect_json_outputs_core_report(csv_pair: tuple[Path, Path]) -> None:
    result = runner.invoke(cli_main.app, ["inspect", str(csv_pair[0]), "--json"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["operation"] == "inspect"
    assert payload["datasets"][0]["name"] == csv_pair[0].name
    assert "findings" in payload


def test_inspect_human_output_includes_profiles_and_stages(csv_pair: tuple[Path, Path]) -> None:
    result = runner.invoke(cli_main.app, ["inspect", str(csv_pair[0])])

    assert result.exit_code == 0, result.output
    assert "TraceIQ investigation" in result.stdout
    assert "Dataset profiles" in result.stdout
    assert "Investigation stages" in result.stdout


def test_compare_accepts_repeated_key_options(
    monkeypatch: pytest.MonkeyPatch, csv_pair: tuple[Path, Path]
) -> None:
    report = _report(csv_pair)
    received = []

    def capture(request):
        received.append(request)
        return report

    monkeypatch.setattr(cli_main, "run_investigation_from_sources", capture)
    result = runner.invoke(
        cli_main.app,
        [
            "compare",
            str(csv_pair[0]),
            str(csv_pair[1]),
            "--key",
            "account_id",
            "--key",
            "order_id",
            "--json",
        ],
    )

    assert result.exit_code == 0, result.output
    assert received[0].comparison_options.key_columns == ("account_id", "order_id")


def test_persisted_report_can_be_retrieved_as_json(
    tmp_path: Path, csv_pair: tuple[Path, Path]
) -> None:
    database = tmp_path / "reports.sqlite3"
    inspected = runner.invoke(
        cli_main.app,
        ["inspect", str(csv_pair[0]), "--persist", "--db", str(database), "--json"],
    )
    assert inspected.exit_code == 0, inspected.output
    saved = json.loads(inspected.stdout)

    retrieved = runner.invoke(
        cli_main.app, ["report", saved["report_id"], "--db", str(database), "--json"]
    )

    assert retrieved.exit_code == 0, retrieved.output
    assert json.loads(retrieved.stdout) == saved


def test_existing_report_id_is_rejected_without_overwrite(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, csv_pair: tuple[Path, Path]
) -> None:
    report = _report(csv_pair).model_copy(update={"report_id": "fixed-report-id"})
    monkeypatch.setattr(cli_main, "run_investigation_from_sources", lambda _request: report)
    database = tmp_path / "reports.sqlite3"
    args = ["inspect", str(csv_pair[0]), "--persist", "--db", str(database)]

    first = runner.invoke(cli_main.app, args)
    second = runner.invoke(cli_main.app, args)

    assert first.exit_code == 0, first.output
    assert second.exit_code == 1
    assert "already exists" in second.output
    assert DuplicateReportIdError.__name__ not in second.output


def test_missing_report_returns_operational_error(tmp_path: Path) -> None:
    result = runner.invoke(
        cli_main.app,
        ["report", "missing-report", "--db", str(tmp_path / "reports.sqlite3")],
    )

    assert result.exit_code == 1
    assert "not found" in result.output


def test_invalid_database_path_returns_operational_error(
    tmp_path: Path, csv_pair: tuple[Path, Path]
) -> None:
    result = runner.invoke(
        cli_main.app,
        ["inspect", str(csv_pair[0]), "--persist", "--db", str(tmp_path)],
    )

    assert result.exit_code == 1
    assert "Error:" in result.output


def test_invalid_command_usage_returns_two() -> None:
    result = runner.invoke(cli_main.app, ["compare"])

    assert result.exit_code == 2


def test_partial_report_is_printed_persisted_and_returns_three(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, csv_pair: tuple[Path, Path]
) -> None:
    report = _report(csv_pair)
    failed_profile = AnalysisStageResult(
        stage=report.stages[0].stage,
        status=AnalysisStageStatus.FAILED,
        dataset_id=report.stages[0].dataset_id,
        error_code="TEST_FAILURE",
        message="Synthetic failure for CLI test",
    )
    partial = report.model_copy(
        update={
            "analysis_status": InvestigationStatus.PARTIAL,
            "stages": (failed_profile, *report.stages[1:]),
        }
    )
    monkeypatch.setattr(cli_main, "run_investigation_from_sources", lambda _request: partial)
    database = tmp_path / "partial.sqlite3"

    result = runner.invoke(
        cli_main.app,
        ["inspect", str(csv_pair[0]), "--json", "--persist", "--db", str(database)],
    )

    assert result.exit_code == 3
    assert json.loads(result.stdout)["analysis_status"] == "partial"
    saved = runner.invoke(
        cli_main.app, ["report", partial.report_id, "--json", "--db", str(database)]
    )
    assert saved.exit_code == 3
    assert json.loads(saved.stdout)["analysis_status"] == "partial"
