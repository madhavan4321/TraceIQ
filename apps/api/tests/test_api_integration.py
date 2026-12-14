"""Integration tests for API routes backed by the real TraceIQ core."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from traceiq_api import main as api


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(api, "REPORT_DB_PATH", tmp_path / "reports.sqlite3")
    with TestClient(api.app) as test_client:
        yield test_client


def _upload(name: str, content: str) -> tuple[str, str, str]:
    return name, content, "text/csv"


def test_health_reports_service_status(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_inspect_upload_runs_core_and_returns_profile(client: TestClient) -> None:
    response = client.post(
        "/v1/inspect",
        files={"file": _upload("customers.csv", "id,name\n1,Ada\n2,Lin\n")},
    )

    assert response.status_code == 200, response.text
    report = response.json()
    assert report["operation"] == "inspect"
    assert report["analysis_status"] == "complete"
    assert report["dataset_profiles"][0]["profile"]["row_count"] == 2
    assert report["datasets"][0]["name"] == "customers.csv"


def test_compare_uploads_support_keyed_comparison_and_composite_keys(
    client: TestClient,
) -> None:
    response = client.post(
        "/v1/compare",
        files=[
            ("baseline", _upload("old.csv", "account,line,amount\nA,1,10\nA,2,20\n")),
            ("candidate", _upload("new.csv", "account,line,amount\nA,1,11\nA,3,30\n")),
            ("key_columns", (None, "account")),
            ("key_columns", (None, "line")),
        ],
    )

    assert response.status_code == 200, response.text
    report = response.json()
    assert report["operation"] == "compare"
    assert report["summary"]["totals"]["records_added"] == 1
    assert report["summary"]["totals"]["records_removed"] == 1
    assert report["summary"]["totals"]["records_modified"] == 1


def test_compare_without_keys_uses_multiset_counts(client: TestClient) -> None:
    response = client.post(
        "/v1/compare",
        files=[
            ("baseline", _upload("old.csv", "name,amount\nAda,10\nLin,20\n")),
            ("candidate", _upload("new.csv", "name,amount\nAda,10\nSam,30\n")),
        ],
    )

    assert response.status_code == 200, response.text
    totals = response.json()["summary"]["totals"]
    assert totals["records_added"] == 1
    assert totals["records_removed"] == 1
    assert totals["records_modified"] == 0


def test_persisted_inspection_can_be_retrieved(client: TestClient) -> None:
    created = client.post(
        "/v1/inspect",
        files={"file": _upload("orders.csv", "id,total\n1,25\n")},
        data={"persist": "true"},
    )

    assert created.status_code == 200, created.text
    report = created.json()
    retrieved = client.get(f"/v1/reports/{report['report_id']}")

    assert retrieved.status_code == 200, retrieved.text
    assert retrieved.json() == report


def test_malformed_csv_maps_to_unprocessable_entity(client: TestClient) -> None:
    response = client.post(
        "/v1/inspect",
        files={"file": _upload("malformed.csv", "a,b\n1,2\n3,4,5\n")},
    )

    assert response.status_code == 422


def test_upload_size_limit_is_enforced(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "MAX_UPLOAD_BYTES", 8)

    response = client.post(
        "/v1/inspect",
        files={"file": _upload("large.csv", "id,value\n1,too large\n")},
    )

    assert response.status_code == 413


def test_unknown_persisted_report_returns_not_found(client: TestClient) -> None:
    response = client.get("/v1/reports/no-such-report")

    assert response.status_code == 404
