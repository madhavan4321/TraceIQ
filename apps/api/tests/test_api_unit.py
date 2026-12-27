"""Unit tests for HTTP request handling and core/storage delegation."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from traceiq.models import (
    AnalysisStage,
    AnalysisStageResult,
    AnalysisStageStatus,
    DatasetProfile,
    DatasetProfileResult,
    DatasetReference,
    InvestigationReport,
    InvestigationStatus,
    InvestigationSummary,
)
from traceiq.storage.reports import (
    DuplicateReportIdError,
    ReportNotFoundError,
    ReportStoreError,
)
from traceiq_api import main as api_main

client = TestClient(api_main.app)


def _report(operation: str = "inspect") -> InvestigationReport:
    datasets = tuple(
        DatasetReference(
            dataset_id=f"dataset-{index}",
            name=f"file-{index}.csv",
            content_sha256="0" * 64,
        )
        for index in range(1 if operation == "inspect" else 2)
    )
    profiles = tuple(
        DatasetProfileResult(
            dataset_id=dataset.dataset_id,
            profile=DatasetProfile(row_count=0, column_count=0),
        )
        for dataset in datasets
    )
    stages = tuple(
        AnalysisStageResult(
            stage=AnalysisStage.PROFILE,
            status=AnalysisStageStatus.COMPLETED,
            dataset_id=dataset.dataset_id,
        )
        for dataset in datasets
    )
    if operation == "compare":
        stages += (
            AnalysisStageResult(stage=AnalysisStage.SCHEMA, status=AnalysisStageStatus.COMPLETED),
            AnalysisStageResult(stage=AnalysisStage.RECORDS, status=AnalysisStageStatus.COMPLETED),
        )
    return InvestigationReport(
        report_id="unit-report",
        operation=operation,
        datasets=datasets,
        dataset_profiles=profiles,
        stages=stages,
        summary=InvestigationSummary(finding_count=0),
    )


def test_health_endpoint_returns_service_status() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_core_investigations_are_serialized_within_the_api_process() -> None:
    first_entered = threading.Event()
    second_entered = threading.Event()
    release_first = threading.Event()
    active_calls = 0
    state_lock = threading.Lock()

    def operation() -> str:
        nonlocal active_calls
        with state_lock:
            active_calls += 1
            if active_calls == 1:
                first_entered.set()
            else:
                second_entered.set()
        try:
            release_first.wait(timeout=2)
            return "complete"
        finally:
            with state_lock:
                active_calls -= 1

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(api_main._run_serialized, operation)
        assert first_entered.wait(timeout=1)
        second = executor.submit(api_main._run_serialized, operation)
        overlapped = second_entered.wait(timeout=0.1)
        release_first.set()
        assert first.result(timeout=1) == "complete"
        assert second.result(timeout=1) == "complete"

    assert not overlapped


def test_inspect_delegates_to_core_and_cleans_staged_upload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    received: list[Any] = []
    staged_paths: list[Path] = []

    def run(request):
        received.append(request)
        source_path = request.datasets[0].path
        staged_paths.append(source_path)
        assert source_path.read_bytes() == b"id,value\n1,alpha\n"
        return _report()

    monkeypatch.setattr(api_main, "run_investigation_from_sources", run)

    response = client.post(
        "/v1/inspect",
        files={"file": ("sample.csv", b"id,value\n1,alpha\n", "text/csv")},
    )

    assert response.status_code == 200
    assert response.json()["report_id"] == "unit-report"
    assert received[0].operation == "inspect"
    assert received[0].datasets[0].name == "sample.csv"
    assert staged_paths and not staged_paths[0].exists()


def test_compare_accepts_repeated_key_columns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    received: list[Any] = []

    def run(request):
        received.append(request)
        return _report("compare")

    monkeypatch.setattr(api_main, "run_investigation_from_sources", run)

    response = client.post(
        "/v1/compare",
        files=[
            ("baseline", ("before.csv", b"account_id,order_id\nA,1\n", "text/csv")),
            ("candidate", ("after.csv", b"account_id,order_id\nA,2\n", "text/csv")),
            ("key_columns", (None, "account_id")),
            ("key_columns", (None, "order_id")),
        ],
    )

    assert response.status_code == 200, response.text
    assert received[0].comparison_options.key_columns == ("account_id", "order_id")
    assert len(received[0].datasets) == 2


def test_missing_required_compare_upload_returns_validation_error() -> None:
    response = client.post(
        "/v1/compare",
        files={"baseline": ("before.csv", b"id\n1\n", "text/csv")},
    )

    assert response.status_code == 422


def test_upload_over_configured_limit_is_rejected_before_core_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(api_main, "MAX_UPLOAD_BYTES", 4)
    monkeypatch.setattr(
        api_main,
        "run_investigation_from_sources",
        lambda _request: pytest.fail("core must not run for oversized uploads"),
    )

    response = client.post(
        "/v1/inspect",
        files={"file": ("large.csv", b"id,value\n1,alpha\n", "text/csv")},
    )

    assert response.status_code == 413


def test_invalid_csv_error_maps_to_unprocessable_entity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        api_main,
        "run_investigation_from_sources",
        lambda _request: (_ for _ in ()).throw(ValueError("invalid CSV")),
    )

    response = client.post(
        "/v1/inspect",
        files={"file": ("bad.csv", b"id\n1\n", "text/csv")},
    )

    assert response.status_code == 422


def test_core_partial_report_with_malformed_csv_stage_maps_to_422(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = _report()
    failed_profile = AnalysisStageResult(
        stage=AnalysisStage.PROFILE,
        status=AnalysisStageStatus.FAILED,
        dataset_id=report.datasets[0].dataset_id,
        error_code="MalformedCsvError",
        message="CSV rows have inconsistent field counts",
    )
    partial_report = InvestigationReport(
        report_id=report.report_id,
        operation="inspect",
        datasets=report.datasets,
        stages=(failed_profile,),
        summary=report.summary,
        analysis_status=InvestigationStatus.PARTIAL,
    )
    monkeypatch.setattr(
        api_main, "run_investigation_from_sources", lambda _request: partial_report
    )

    response = client.post(
        "/v1/inspect",
        files={"file": ("bad.csv", b"id,value\n1\n", "text/csv")},
    )

    assert response.status_code == 422
    assert "inconsistent field counts" in response.json()["detail"]


def test_unpersisted_investigation_does_not_open_report_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(api_main, "run_investigation_from_sources", lambda _request: _report())
    monkeypatch.setattr(
        api_main,
        "ReportStore",
        lambda *_args, **_kwargs: pytest.fail("store must remain unopened unless requested"),
    )

    response = client.post(
        "/v1/inspect",
        files={"file": ("sample.csv", b"id\n1\n", "text/csv")},
    )

    assert response.status_code == 200


def test_persisted_report_can_be_retrieved(monkeypatch: pytest.MonkeyPatch) -> None:
    report = _report()
    saved: list[InvestigationReport] = []

    class FakeStore:
        def __init__(self, _path: Path) -> None:
            pass

        def save(self, value: InvestigationReport) -> None:
            saved.append(value)

        def get(self, report_id: str) -> InvestigationReport:
            assert report_id == report.report_id
            return report

    monkeypatch.setattr(api_main, "ReportStore", FakeStore)
    monkeypatch.setattr(api_main, "run_investigation_from_sources", lambda _request: report)

    created = client.post(
        "/v1/inspect",
        data={"persist": "true"},
        files={"file": ("sample.csv", b"id\n1\n", "text/csv")},
    )
    retrieved = client.get("/v1/reports/unit-report")

    assert created.status_code == 200
    assert retrieved.status_code == 200
    assert retrieved.json()["report_id"] == "unit-report"
    assert saved == [report]


@pytest.mark.parametrize(
    ("store_error", "expected_status"),
    [
        (ReportNotFoundError("missing"), 404),
        (DuplicateReportIdError("duplicate"), 409),
        (ReportStoreError("database unavailable"), 500),
    ],
)
def test_report_store_errors_map_to_http_statuses(
    monkeypatch: pytest.MonkeyPatch,
    store_error: Exception,
    expected_status: int,
) -> None:
    class FailingStore:
        def __init__(self, _path: Path) -> None:
            pass

        def get(self, _report_id: str) -> InvestigationReport:
            raise store_error

        def save(self, _report: InvestigationReport) -> None:
            raise store_error

    monkeypatch.setattr(api_main, "ReportStore", FailingStore)

    if isinstance(store_error, DuplicateReportIdError):
        monkeypatch.setattr(api_main, "run_investigation_from_sources", lambda _request: _report())
        response = client.post(
            "/v1/inspect",
            data={"persist": "true"},
            files={"file": ("sample.csv", b"id\n1\n", "text/csv")},
        )
    else:
        response = client.get("/v1/reports/example")

    assert response.status_code == expected_status
