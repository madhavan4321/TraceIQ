"""Measure staging plus keyed record comparison on deterministic generated CSV data.

Run from the repo root with:
    .venv\\Scripts\\python.exe packages\\traceiq-core\\benchmarks\\benchmark_record_comparison.py

Use --rows to override the default 100k and 1M row cases. Each input is staged once
to temporary Parquet before lazy Parquet scans are passed to the comparison engine.
Peak working set is sampled every 10 ms using the Windows process API; very brief
peaks can fall between samples. The benchmark is descriptive, not a CI threshold.
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import hashlib
import json
import os
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

from traceiq.comparison.records import compare_records
from traceiq.ingestion import stage_csv_to_parquet
from traceiq.models import ComparisonOptions, DatasetMetadata, InvestigationRequest
from traceiq.reporting.assembly import run_investigation


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _working_set_bytes() -> int:
    if os.name != "nt":
        raise OSError("this benchmark currently measures peak working set using Windows APIs")
    process = ctypes.WinDLL("kernel32", use_last_error=True).GetCurrentProcess
    process.restype = ctypes.c_void_p
    handle = process()
    counters = _ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    success = psapi.GetProcessMemoryInfo(
        ctypes.c_void_p(handle), ctypes.byref(counters), ctypes.sizeof(counters)
    )
    if not success:
        raise ctypes.WinError(ctypes.get_last_error())
    return int(counters.WorkingSetSize)


class _PeakSampler:
    def __init__(self, interval_seconds: float = 0.01) -> None:
        self._interval = interval_seconds
        self._stop = threading.Event()
        self._peak = _working_set_bytes()
        self._thread = threading.Thread(
            target=self._sample, name="working-set-sampler", daemon=True
        )

    def _sample(self) -> None:
        while not self._stop.wait(self._interval):
            self._peak = max(self._peak, _working_set_bytes())

    def __enter__(self) -> _PeakSampler:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join()
        self._peak = max(self._peak, _working_set_bytes())

    @property
    def peak_bytes(self) -> int:
        return self._peak


def _write_baseline(path: Path, rows: int) -> None:
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(("id", "name", "group"))
        for row_id in range(rows):
            writer.writerow((row_id, f"name-{row_id % 10_000}", row_id % 100))


def _write_candidate(path: Path, rows: int) -> None:
    removed_modulus = 20
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(("id", "name", "group"))
        for row_id in range(rows):
            if row_id % removed_modulus == 0:
                continue
            name = f"changed-{row_id % 10_000}" if row_id % 10 == 1 else f"name-{row_id % 10_000}"
            writer.writerow((row_id, name, row_id % 100))
        added_count = max(1, rows // removed_modulus)
        for offset in range(added_count):
            row_id = rows + offset
            writer.writerow((row_id, f"added-{row_id % 10_000}", row_id % 100))


def _metadata(path: Path, dataset_id: str) -> DatasetMetadata:
    digest = hashlib.sha256()
    size_bytes = 0
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
            size_bytes += len(chunk)
    return DatasetMetadata(
        dataset_id=dataset_id,
        name=path.name,
        snapshot_path=str(path),
        size_bytes=size_bytes,
        content_sha256=digest.hexdigest(),
        created_at=datetime.now(UTC),
    )


def _benchmark(rows: int, mode: str, record_mode: str = "keyed") -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="traceiq-record-benchmark-") as temp_name:
        root = Path(temp_name)
        baseline_csv, candidate_csv = root / "baseline.csv", root / "candidate.csv"
        _write_baseline(baseline_csv, rows)
        _write_candidate(candidate_csv, rows)
        baseline_parquet, candidate_parquet = root / "baseline.parquet", root / "candidate.parquet"
        options = ComparisonOptions(
            key_columns=("id",) if record_mode == "keyed" else (), example_limit=10
        )
        baseline_metadata = _metadata(baseline_csv, "benchmark-baseline")
        candidate_metadata = _metadata(candidate_csv, "benchmark-candidate")

        started = time.perf_counter()
        with _PeakSampler() as sampler:
            if mode == "records":
                stage_csv_to_parquet(baseline_csv, baseline_parquet)
                stage_csv_to_parquet(candidate_csv, candidate_parquet)
                result = compare_records(
                    pl.scan_parquet(baseline_parquet),
                    pl.scan_parquet(candidate_parquet),
                    options,
                    baseline_dataset_id="benchmark-baseline",
                    candidate_dataset_id="benchmark-candidate",
                )
                status = result.status.value
                counts = result.counts.model_dump(mode="json")
                finding_count = len(result.findings)
                examples = sum(len(f.evidence.examples) for f in result.findings)
            else:
                report = run_investigation(
                    InvestigationRequest(
                        operation="compare",
                        datasets=(baseline_metadata, candidate_metadata),
                        comparison_options=options,
                    )
                )
                status = report.analysis_status.value
                counts = report.summary.totals
                finding_count = len(report.findings)
                examples = sum(len(f.evidence.examples) for f in report.findings)
        elapsed_seconds = time.perf_counter() - started

        return {
            "rows_per_baseline": rows,
            "mode": mode,
            "record_mode": record_mode if mode == "records" else "keyed",
            "input_bytes": baseline_csv.stat().st_size + candidate_csv.stat().st_size,
            "elapsed_seconds": round(elapsed_seconds, 3),
            "peak_working_set_bytes": sampler.peak_bytes,
            "status": status,
            "counts": counts,
            "finding_count": finding_count,
            "finding_examples": examples,
            "example_limit": options.example_limit,
        }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", nargs="+", type=int, default=[100_000, 1_000_000])
    parser.add_argument(
        "--mode",
        choices=("records", "investigation", "both"),
        default="both",
        help="benchmark staged comparison only, full investigation, or both",
    )
    parser.add_argument(
        "--record-mode",
        choices=("keyed", "multiset", "both"),
        default="both",
        help="benchmark keyed records, keyless multiset rows, or both direct modes",
    )
    args = parser.parse_args(argv)
    if any(rows < 1 for rows in args.rows):
        parser.error("row counts must be positive")
    for row_count in args.rows:
        modes = ("records", "investigation") if args.mode == "both" else (args.mode,)
        for mode in modes:
            record_modes = (
                ("keyed", "multiset")
                if mode == "records" and args.record_mode == "both"
                else (args.record_mode,)
                if mode == "records"
                else ("keyed",)
            )
            for record_mode in record_modes:
                print(json.dumps(_benchmark(row_count, mode, record_mode), sort_keys=True))


if __name__ == "__main__":
    main()
