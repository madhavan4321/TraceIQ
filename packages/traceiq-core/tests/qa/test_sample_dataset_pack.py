"""Read-only integration checks against the extracted sample CSV pack."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from traceiq.ingestion import CsvEncodingError, MalformedCsvError, profile_csv
from traceiq.models import (
    ComparisonOptions,
    DatasetMetadata,
    FindingKind,
    InvestigationRequest,
)
from traceiq.reporting.assembly import run_investigation

DATA_ROOT = (
    Path(__file__).resolve().parents[4] / "examples" / "test-data" / "traceiq_sample_datasets"
)
FIXED_TIME = datetime(2026, 10, 31, tzinfo=UTC)


def _metadata(path: Path, dataset_id: str) -> DatasetMetadata:
    content = path.read_bytes()
    return DatasetMetadata(
        dataset_id=dataset_id,
        name=path.name,
        snapshot_path=str(path),
        size_bytes=len(content),
        content_sha256=hashlib.sha256(content).hexdigest(),
        created_at=FIXED_TIME,
    )


def _compare(
    scenario: str,
    *,
    key_columns: tuple[str, ...] = (),
):
    directory = DATA_ROOT / scenario
    return run_investigation(
        InvestigationRequest(
            operation="compare",
            datasets=(
                _metadata(directory / "baseline.csv", f"{scenario}-baseline"),
                _metadata(directory / "candidate.csv", f"{scenario}-candidate"),
            ),
            comparison_options=ComparisonOptions(key_columns=key_columns),
        )
    )


def test_sample_pack_has_eight_scenarios_and_eighteen_files() -> None:
    assert len([path for path in DATA_ROOT.iterdir() if path.is_dir()]) == 8
    assert len([path for path in DATA_ROOT.rglob("*") if path.is_file()]) == 18


def test_01_customer_records_keyed_expected_counts() -> None:
    report = _compare("01_customer_records", key_columns=("customer_id",))

    assert report.summary.totals["records_added"] == 1
    assert report.summary.totals["records_removed"] == 1
    assert report.summary.totals["records_modified"] == 2


def test_02_schema_drift_columns_match_and_inference_is_recorded() -> None:
    report = _compare("02_schema_drift", key_columns=("order_id",))

    assert report.summary.totals["schema_added_columns"] == 1
    assert report.summary.totals["schema_removed_columns"] == 1
    assert report.summary.totals["schema_type_changes"] == 0
    assert not any(finding.kind == FindingKind.SCHEMA_TYPE_CHANGED for finding in report.findings)
    # CSV inference parses quoted numeric-looking values as numeric in both files.
    profiles = {item.dataset_id: item.profile for item in report.dataset_profiles}
    assert profiles["02_schema_drift-baseline"].columns[2].logical_type.value == "float"
    assert profiles["02_schema_drift-candidate"].columns[2].logical_type.value == "float"


def test_03_keyless_multiset_counts_added_and_removed_occurrences() -> None:
    report = _compare("03_keyless_multiset")

    assert report.summary.totals["records_added"] == 1
    assert report.summary.totals["records_removed"] == 1
    assert report.summary.totals["records_modified"] == 0


def test_04_duplicate_keys_are_non_comparable() -> None:
    report = _compare("04_invalid_duplicate_keys", key_columns=("customer_id",))

    invalid = [
        finding for finding in report.findings if finding.kind == FindingKind.INVALID_COMPARISON_KEY
    ]
    assert len(invalid) == 1
    assert invalid[0].counts["invalid_key_rows"] == 2
    assert report.summary.totals["records_added"] == 0
    assert report.summary.totals["records_removed"] == 0
    assert report.summary.totals["records_modified"] == 0


def test_05_blank_key_is_rejected_as_null_key() -> None:
    report = _compare("05_invalid_null_keys", key_columns=("customer_id",))

    invalid = next(
        finding for finding in report.findings if finding.kind == FindingKind.INVALID_COMPARISON_KEY
    )
    assert invalid.counts["invalid_key_rows"] == 1
    assert report.summary.totals["records_added"] == 0
    assert report.summary.totals["records_removed"] == 0
    assert report.summary.totals["records_modified"] == 0


def test_06_nulls_and_duplicate_profiles_match_actual_full_row_semantics() -> None:
    report = _compare("06_nulls_and_duplicates", key_columns=("record_id",))
    profiles = {item.dataset_id: item.profile for item in report.dataset_profiles}

    assert profiles["06_nulls_and_duplicates-baseline"].row_count == 4
    assert profiles["06_nulls_and_duplicates-baseline"].duplicate_row_count == 0
    assert profiles["06_nulls_and_duplicates-baseline"].columns[2].null_count == 2
    assert profiles["06_nulls_and_duplicates-candidate"].row_count == 5
    assert profiles["06_nulls_and_duplicates-candidate"].duplicate_row_count == 0
    assert profiles["06_nulls_and_duplicates-candidate"].columns[2].null_count == 3
    assert report.summary.totals["records_added"] == 1
    assert report.summary.totals["records_removed"] == 0
    assert report.summary.totals["records_modified"] == 1


def test_07_case_sensitive_keys_remain_distinct() -> None:
    report = _compare("07_case_sensitive", key_columns=("code",))

    assert report.summary.totals["records_added"] == 1
    assert report.summary.totals["records_removed"] == 1
    assert report.summary.totals["records_modified"] == 0


@pytest.mark.parametrize(
    ("filename", "error_type"),
    [
        ("malformed.csv", MalformedCsvError),
        ("invalid_utf8.csv", CsvEncodingError),
    ],
)
def test_08_parser_error_files_raise_typed_errors(
    filename: str,
    error_type: type[Exception],
) -> None:
    with pytest.raises(error_type):
        profile_csv(DATA_ROOT / "08_parser_errors" / filename)
