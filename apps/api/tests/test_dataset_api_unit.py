"""Unit tests for persisted dataset API delegation and response safety."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from traceiq.models import (
    AnalysisStage,
    AnalysisStageResult,
    AnalysisStageStatus,
    ComparisonOptions,
    DatasetFormat,
    DatasetMetadata,
    DatasetProfile,
    DatasetProfileResult,
    DatasetReference,
    InvestigationReport,
    InvestigationSummary,
)
from traceiq.storage.datasets import (
    DatasetNotFoundError,
    DatasetSourceError,
    DatasetStoreError,
    DuplicateDatasetIdError,
)
from traceiq_api import main as api_main

client = TestClient(api_main.app)


def _metadata(dataset_id: str = "sample-1", name: str = "sample.csv") -> DatasetMetadata:
    return DatasetMetadata(
        dataset_id=dataset_id,
        name=name,
        format=DatasetFormat.CSV,
        snapshot_path="C:/private/traceiq/snapshots/secret.csv",
        size_bytes=12,
        content_sha256="a" * 64,
        created_at=datetime(2026, 12, 14, tzinfo=UTC),
    )


def _report(operation: str) -> InvestigationReport:
    datasets = tuple(
        DatasetReference(
            dataset_id=item.dataset_id,
            name=item.name,
            content_sha256=item.content_sha256,
        )
        for item in FakeStore.items[: 1 if operation == "inspect" else 2]
    )
    profiles = tuple(
        DatasetProfileResult(
            dataset_id=item.dataset_id,
            profile=DatasetProfile(row_count=0, column_count=0),
        )
        for item in datasets
    )
    stages = tuple(
        AnalysisStageResult(
            stage=AnalysisStage.PROFILE,
            status=AnalysisStageStatus.COMPLETED,
            dataset_id=item.dataset_id,
        )
        for item in datasets
    )
    if operation == "compare":
        stages += (
            AnalysisStageResult(stage=AnalysisStage.SCHEMA, status=AnalysisStageStatus.COMPLETED),
            AnalysisStageResult(stage=AnalysisStage.RECORDS, status=AnalysisStageStatus.COMPLETED),
        )
    return InvestigationReport(
        report_id=f"stored-{operation}",
        operation=operation,
        datasets=datasets,
        dataset_profiles=profiles,
        stages=stages,
        summary=InvestigationSummary(finding_count=0),
    )


class FakeStore:
    items = [_metadata()]
    error: Exception | None = None
    added: list[tuple[Path, str | None, str | None]] = []
    captured_bytes: list[bytes] = []
    deleted: list[str] = []

    def __init__(self, _path: Path) -> None:
        pass

    def add_csv(self, path: Path, *, dataset_id: str | None = None, name: str | None = None):
        self.added.append((path, dataset_id, name))
        self.captured_bytes.append(path.read_bytes())
        if self.error:
            raise self.error
        return _metadata(dataset_id or "generated-id", name or "sample.csv")

    def list(self):
        if self.error:
            raise self.error
        return self.items

    def get(self, dataset_id: str):
        if self.error:
            raise self.error
        for item in self.items:
            if item.dataset_id == dataset_id:
                return item
        raise DatasetNotFoundError(dataset_id)

    def delete(self, dataset_id: str) -> None:
        if self.error:
            raise self.error
        self.deleted.append(dataset_id)


@pytest.fixture(autouse=True)
def reset_fake_store(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeStore.items = [_metadata()]
    FakeStore.error = None
    FakeStore.added = []
    FakeStore.captured_bytes = []
    FakeStore.deleted = []
    monkeypatch.setattr(api_main, "DatasetStore", FakeStore)


def test_upload_delegates_to_dataset_store_and_hides_snapshot_path(tmp_path: Path) -> None:
    response = client.post(
        "/v1/datasets",
        data={"dataset_id": "uploaded-1", "name": "friendly.csv"},
        files={"file": ("client.csv", b"id,value\n1,alpha\n", "text/csv")},
    )

    assert response.status_code == 201, response.text
    assert response.json()["dataset_id"] == "uploaded-1"
    assert response.json()["name"] == "friendly.csv"
    assert "snapshot_path" not in response.json()
    assert "private" not in response.text
    staged_path, dataset_id, name = FakeStore.added[0]
    assert dataset_id == "uploaded-1"
    assert name == "friendly.csv"
    assert FakeStore.captured_bytes == [b"id,value\n1,alpha\n"]
    assert not staged_path.exists()


def test_list_detail_and_delete_delegate_to_store() -> None:
    listed = client.get("/v1/datasets")
    detail = client.get("/v1/datasets/sample-1")
    deleted = client.delete("/v1/datasets/sample-1")

    assert listed.status_code == detail.status_code == 200
    assert deleted.status_code == 204
    assert listed.json()[0]["dataset_id"] == "sample-1"
    assert detail.json()["name"] == "sample.csv"
    assert "snapshot_path" not in listed.text + detail.text
    assert FakeStore.deleted == ["sample-1"]


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (DuplicateDatasetIdError("duplicate"), 409),
        (DatasetNotFoundError("missing"), 404),
        (DatasetSourceError("invalid CSV"), 422),
        (DatasetStoreError("storage failed"), 500),
    ],
)
def test_dataset_store_errors_map_to_http_statuses(
    error: Exception, status: int
) -> None:
    FakeStore.error = error
    if isinstance(error, DuplicateDatasetIdError) or isinstance(error, DatasetSourceError):
        response = client.post(
            "/v1/datasets",
            data={"dataset_id": "sample-1"},
            files={"file": ("sample.csv", b"id\n1\n", "text/csv")},
        )
    else:
        response = client.get("/v1/datasets/missing")
    assert response.status_code == status


def test_inspect_by_id_builds_core_request_and_can_persist_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request_args: list[Any] = []
    persist_calls: list[tuple[InvestigationReport, bool]] = []

    def run(request):
        request_args.append(request)
        return _report("inspect")

    monkeypatch.setattr(api_main, "run_investigation", run)
    monkeypatch.setattr(
        api_main,
        "_persist_report",
        lambda report, persist: persist_calls.append((report, persist)),
    )

    response = client.post("/v1/datasets/sample-1/inspect", json={"persist": True})

    assert response.status_code == 200, response.text
    assert request_args[0].operation == "inspect"
    assert request_args[0].datasets == (_metadata(),)
    assert persist_calls[0][1] is True


def test_compare_by_ids_passes_key_columns_and_persistence_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    FakeStore.items = [_metadata("before"), _metadata("after", "after.csv")]
    requests: list[Any] = []
    persistence: list[bool] = []

    def run(request):
        requests.append(request)
        return _report("compare")

    monkeypatch.setattr(api_main, "run_investigation", run)
    monkeypatch.setattr(
        api_main,
        "_persist_report",
        lambda _report, persist: persistence.append(persist),
    )

    response = client.post(
        "/v1/dataset-comparisons",
        json={
            "baseline_dataset_id": "before",
            "candidate_dataset_id": "after",
            "key_columns": ["account_id", "order_id"],
            "persist": True,
        },
    )

    assert response.status_code == 200, response.text
    assert requests[0].operation == "compare"
    assert requests[0].datasets == tuple(FakeStore.items)
    assert requests[0].comparison_options == ComparisonOptions(
        key_columns=("account_id", "order_id")
    )
    assert persistence == [True]
