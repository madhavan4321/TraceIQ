"""Behavioral checks for durable dataset snapshot storage."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from traceiq.models import DatasetFormat, InvestigationRequest
from traceiq.reporting.assembly import run_investigation
from traceiq.storage import (
    DatasetNotFoundError,
    DatasetSourceError,
    DatasetStore,
    DatasetStoreError,
    DuplicateDatasetIdError,
)


@pytest.fixture
def source_csv(tmp_path: Path) -> Path:
    path = tmp_path / "source.csv"
    path.write_bytes(b"id,name\n1,Ada\n2,Lin\n")
    return path


def test_add_csv_persists_exact_bytes_and_metadata(tmp_path: Path, source_csv: Path) -> None:
    store = DatasetStore(tmp_path / "store")
    expected = source_csv.read_bytes()

    metadata = store.add_csv(source_csv, dataset_id="customers-v1", name="customers.csv")

    snapshot = Path(metadata.snapshot_path)
    assert snapshot.read_bytes() == expected
    assert snapshot.parent == (tmp_path / "store" / "snapshots").resolve()
    assert metadata.dataset_id == "customers-v1"
    assert metadata.name == "customers.csv"
    assert metadata.format == DatasetFormat.CSV
    assert metadata.size_bytes == len(expected)
    assert metadata.content_sha256 == hashlib.sha256(expected).hexdigest()
    assert metadata.created_at.tzinfo is not None


def test_metadata_survives_store_reopen(tmp_path: Path, source_csv: Path) -> None:
    store_path = tmp_path / "store"
    created = DatasetStore(store_path).add_csv(source_csv, dataset_id="persisted")

    retrieved = DatasetStore(store_path).get("persisted")

    assert retrieved == created
    assert Path(retrieved.snapshot_path).is_file()


def test_list_is_deterministic_and_case_sensitive(tmp_path: Path, source_csv: Path) -> None:
    store = DatasetStore(tmp_path / "store")
    store.add_csv(source_csv, dataset_id="DatasetA")
    store.add_csv(source_csv, dataset_id="dataseta")

    first = store.list()
    second = store.list()

    assert first == second
    assert {item.dataset_id for item in first} == {"DatasetA", "dataseta"}


def test_duplicate_dataset_id_does_not_replace_snapshot(
    tmp_path: Path, source_csv: Path
) -> None:
    store = DatasetStore(tmp_path / "store")
    original = store.add_csv(source_csv, dataset_id="same-id")
    replacement = tmp_path / "replacement.csv"
    replacement.write_bytes(b"different,content\n")

    with pytest.raises(DuplicateDatasetIdError):
        store.add_csv(replacement, dataset_id="same-id")

    assert store.get("same-id") == original
    assert Path(original.snapshot_path).read_bytes() == source_csv.read_bytes()
    assert tuple(Path(original.snapshot_path).parent.iterdir()) == (Path(original.snapshot_path),)


@pytest.mark.parametrize("dataset_id", ["../outside", "..\\outside", "", "."])
def test_unsafe_dataset_ids_are_rejected(
    tmp_path: Path, source_csv: Path, dataset_id: str
) -> None:
    store = DatasetStore(tmp_path / "store")

    with pytest.raises(DatasetStoreError):
        store.add_csv(source_csv, dataset_id=dataset_id)


def test_missing_source_is_rejected_without_creating_a_snapshot(tmp_path: Path) -> None:
    store = DatasetStore(tmp_path / "store")

    with pytest.raises(DatasetSourceError):
        store.add_csv(tmp_path / "missing.csv", dataset_id="missing")

    assert store.list() == ()
    assert not tuple((tmp_path / "store" / "snapshots").glob("*.csv"))


def test_invalid_utf8_is_rejected_without_creating_a_snapshot(tmp_path: Path) -> None:
    store = DatasetStore(tmp_path / "store")
    invalid_csv = tmp_path / "invalid.csv"
    invalid_csv.write_bytes(b"name\nAda\xff\n")

    with pytest.raises(DatasetSourceError):
        store.add_csv(invalid_csv, dataset_id="invalid-encoding")

    assert store.list() == ()
    assert not tuple((tmp_path / "store" / "snapshots").glob("*.csv"))


def test_stored_metadata_can_be_used_by_core_investigation(
    tmp_path: Path, source_csv: Path
) -> None:
    metadata = DatasetStore(tmp_path / "store").add_csv(source_csv, dataset_id="profile-me")

    report = run_investigation(
        InvestigationRequest(operation="inspect", datasets=(metadata,))
    )

    assert report.analysis_status.value == "complete"
    assert report.datasets[0].dataset_id == metadata.dataset_id
    assert report.dataset_profiles[0].profile.row_count == 2


def test_delete_removes_snapshot_and_metadata(tmp_path: Path, source_csv: Path) -> None:
    store = DatasetStore(tmp_path / "store")
    metadata = store.add_csv(source_csv, dataset_id="delete-me")
    snapshot = Path(metadata.snapshot_path)

    store.delete("delete-me")

    assert not snapshot.exists()
    assert store.list() == ()
    with pytest.raises(DatasetNotFoundError):
        store.get("delete-me")


def test_get_and_delete_report_unknown_ids(tmp_path: Path) -> None:
    store = DatasetStore(tmp_path / "store")

    with pytest.raises(DatasetNotFoundError):
        store.get("unknown")
    with pytest.raises(DatasetNotFoundError):
        store.delete("unknown")
