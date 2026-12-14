"""Persistent dataset API integration tests using the real core package."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from traceiq_api import main as api


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(api, "REPORT_DB_PATH", tmp_path / "reports.sqlite3")
    monkeypatch.setattr(api, "DATA_STORE_DIR", tmp_path / "datasets")
    with TestClient(api.app) as test_client:
        yield test_client


def _upload(name: str, content: str | bytes) -> tuple[str, str | bytes, str]:
    return name, content, "text/csv"


def _create(client: TestClient, dataset_id: str, csv: str, name: str | None = None):
    fields = {"dataset_id": dataset_id}
    if name is not None:
        fields["name"] = name
    return client.post(
        "/v1/datasets", files={"file": _upload(f"{dataset_id}.csv", csv)}, data=fields
    )


def test_upload_list_and_details_expose_metadata_without_snapshot_path(
    client: TestClient,
) -> None:
    created = _create(client, "customers", "id,name\n1,Ada\n2,Lin\n", "Customers Q4")
    assert created.status_code == 201, created.text
    metadata = created.json()
    assert metadata["dataset_id"] == "customers"
    assert metadata["name"] == "Customers Q4"
    assert metadata["size_bytes"] == len(b"id,name\n1,Ada\n2,Lin\n")
    assert len(metadata["content_sha256"]) == 64
    assert "snapshot_path" not in metadata

    listed = client.get("/v1/datasets")
    assert listed.status_code == 200, listed.text
    assert [item["dataset_id"] for item in listed.json()] == ["customers"]

    details = client.get("/v1/datasets/customers")
    assert details.status_code == 200, details.text
    assert details.json() == metadata


def test_stored_dataset_inspect_runs_real_core_and_can_persist_report(
    client: TestClient,
) -> None:
    assert _create(client, "orders", "id,total\n1,25\n2,40\n").status_code == 201

    response = client.post("/v1/datasets/orders/inspect", json={"persist": True})
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["operation"] == "inspect"
    assert report["analysis_status"] == "complete"
    assert report["dataset_profiles"][0]["profile"]["row_count"] == 2
    assert report["datasets"][0]["dataset_id"] == "orders"
    assert client.get(f"/v1/reports/{report['report_id']}").json() == report


def test_id_based_compare_uses_core_keyed_comparison(client: TestClient) -> None:
    assert _create(client, "old", "id,value\n1,10\n2,20\n").status_code == 201
    assert _create(client, "new", "id,value\n1,11\n3,30\n").status_code == 201

    response = client.post(
        "/v1/dataset-comparisons",
        json={
            "baseline_dataset_id": "old",
            "candidate_dataset_id": "new",
            "key_columns": ["id"],
        },
    )
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["operation"] == "compare"
    assert report["summary"]["totals"]["records_added"] == 1
    assert report["summary"]["totals"]["records_removed"] == 1
    assert report["summary"]["totals"]["records_modified"] == 1


def test_delete_removes_dataset_and_subsequent_access_is_not_found(
    client: TestClient,
) -> None:
    assert _create(client, "temporary", "id\n1\n").status_code == 201

    deleted = client.delete("/v1/datasets/temporary")
    assert deleted.status_code in (200, 204), deleted.text
    assert client.get("/v1/datasets/temporary").status_code == 404
    assert client.get("/v1/datasets").json() == []


def test_duplicate_dataset_id_returns_conflict(client: TestClient) -> None:
    assert _create(client, "same-id", "id\n1\n").status_code == 201

    duplicate = _create(client, "same-id", "id\n2\n")
    assert duplicate.status_code == 409


def test_missing_dataset_routes_return_not_found(client: TestClient) -> None:
    assert client.get("/v1/datasets/no-such-id").status_code == 404
    assert client.post("/v1/datasets/no-such-id/inspect").status_code == 404
    assert (
        client.post(
            "/v1/dataset-comparisons",
            json={"baseline_dataset_id": "missing", "candidate_dataset_id": "missing-too"},
        ).status_code
        == 404
    )


def test_invalid_utf8_upload_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/v1/datasets",
        files={"file": _upload("invalid.csv", b"id,name\n1,\xff\n")},
    )
    assert response.status_code == 422


def test_upload_size_limit_is_enforced_for_persistent_datasets(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api, "MAX_UPLOAD_BYTES", 8)
    response = _create(client, "too-large", "id,value\n1,oversized\n")
    assert response.status_code == 413
    assert client.get("/v1/datasets").json() == []
