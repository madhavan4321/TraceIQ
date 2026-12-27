"""Run reproducible stage-level benchmarks for TraceIQ's CSV workflows.

Run from the repository root after installing traceiq-core:

    .venv\\Scripts\\python.exe packages\\traceiq-core\\benchmarks\\benchmark_workflows.py

Use ``--rows`` to choose deterministic workload sizes and ``--output`` to choose an
explicit JSON result path. By default each run writes a new versioned JSON file under
``packages/traceiq-core/benchmarks/results``. Measurements are descriptive, not CI
thresholds. Generation is excluded from operation timings. File-cache state is not
controlled, and the sampled working-set peak can miss very short spikes.
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import json
import os
import platform
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import polars as pl

from traceiq.ingestion import capture_csv_snapshot, profile_lazy_frame, stage_csv_to_parquet
from traceiq.models import ComparisonOptions, DatasetSource, SourceInvestigationRequest
from traceiq.reporting.assembly import run_investigation_from_sources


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


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _working_set_bytes() -> int:
    if os.name != "nt":
        try:
            import resource
        except ImportError as exc:  # pragma: no cover - platform-specific fallback
            raise OSError("working-set measurement requires Windows or resource support") from exc
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(peak if sys.platform == "darwin" else peak * 1024)

    process = ctypes.WinDLL("kernel32", use_last_error=True).GetCurrentProcess
    process.restype = ctypes.c_void_p
    counters = _ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    success = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo(
        ctypes.c_void_p(process()), ctypes.byref(counters), ctypes.sizeof(counters)
    )
    if not success:
        raise ctypes.WinError(ctypes.get_last_error())
    return int(counters.WorkingSetSize)


def _physical_memory_bytes() -> int | None:
    if os.name == "nt":
        status = _MemoryStatus()
        status.dwLength = ctypes.sizeof(status)
        get_status = ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx
        if get_status(ctypes.byref(status)):
            return int(status.ullTotalPhys)
        return None
    if hasattr(os, "sysconf"):
        try:
            return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
        except (OSError, ValueError):  # pragma: no cover - platform-specific fallback
            return None
    return None


class _PeakSampler:
    def __init__(self, interval_seconds: float = 0.01) -> None:
        self._interval = interval_seconds
        self._stop = threading.Event()
        self._peak_bytes = _working_set_bytes()
        self._thread = threading.Thread(target=self._sample, daemon=True)

    def _sample(self) -> None:
        while not self._stop.wait(self._interval):
            self._peak_bytes = max(self._peak_bytes, _working_set_bytes())

    def __enter__(self) -> _PeakSampler:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join()
        self._peak_bytes = max(self._peak_bytes, _working_set_bytes())

    @property
    def peak_bytes(self) -> int:
        return self._peak_bytes


def _write_csv(path: Path, rows: int, *, candidate: bool, payload_width: int) -> None:
    """Generate stable rows using integer formulas rather than random state."""
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(("id", "category", "amount", "description"))
        for row_id in range(rows):
            amount = (row_id % 100_000) / 100
            if candidate and row_id % 100 == 1:
                amount += 1
            description = f"payload-{row_id % 10_000:04d}" + "x" * payload_width
            writer.writerow((row_id, row_id % 100, f"{amount:.2f}", description))


def _measure(name: str, operation: Callable[[], dict[str, object]]) -> dict[str, object]:
    started = time.perf_counter()
    with _PeakSampler() as sampler:
        metrics = operation()
    return {
        "name": name,
        "elapsed_seconds": round(time.perf_counter() - started, 6),
        "peak_working_set_bytes": sampler.peak_bytes,
        "metrics": metrics,
    }


def _package_version(name: str) -> str | None:
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def _benchmark(rows: int, payload_width: int) -> dict[str, object]:
    with tempfile.TemporaryDirectory(
        prefix=".traceiq-workflow-benchmark-", dir=Path(__file__).parent
    ) as temp_name:
        root = Path(temp_name)
        baseline_csv = root / "baseline.csv"
        candidate_csv = root / "candidate.csv"
        _write_csv(baseline_csv, rows, candidate=False, payload_width=payload_width)
        _write_csv(candidate_csv, rows, candidate=True, payload_width=payload_width)
        baseline_snapshot = root / "snapshot.csv"
        baseline_parquet = root / "baseline.parquet"
        candidate_parquet = root / "candidate.parquet"

        baseline_bytes = baseline_csv.stat().st_size
        candidate_bytes = candidate_csv.stat().st_size
        results: list[dict[str, object]] = []

        def capture() -> dict[str, object]:
            digest, size_bytes = capture_csv_snapshot(baseline_csv, baseline_snapshot)
            return {"source_bytes": baseline_bytes, "snapshot_bytes": size_bytes, "sha256": digest}

        results.append(_measure("csv_snapshot_capture_hash", capture))

        def stage_pair() -> dict[str, object]:
            stage_csv_to_parquet(baseline_csv, baseline_parquet)
            stage_csv_to_parquet(candidate_csv, candidate_parquet)
            return {
                "source_bytes": baseline_bytes + candidate_bytes,
                "parquet_bytes": baseline_parquet.stat().st_size + candidate_parquet.stat().st_size,
                "datasets_staged": 2,
            }

        results.append(_measure("csv_to_parquet_stage_pair", stage_pair))

        def reread_profile() -> dict[str, object]:
            profile = profile_lazy_frame(pl.scan_parquet(baseline_parquet), source=baseline_parquet)
            return {
                "rows": profile.row_count,
                "columns": profile.column_count,
                "duplicate_rows": profile.duplicate_row_count,
                "reread_bytes": baseline_parquet.stat().st_size,
            }

        results.append(_measure("parquet_reread_profile", reread_profile))

        def group_by() -> dict[str, object]:
            grouped = (
                pl.scan_parquet(baseline_parquet)
                .group_by("category")
                .agg(pl.len().alias("rows"), pl.col("amount").sum().alias("amount_sum"))
                .collect(engine="streaming")
            )
            return {"groups": grouped.height, "input_rows": rows}

        results.append(_measure("parquet_group_by", group_by))

        def join() -> dict[str, object]:
            joined = (
                pl.scan_parquet(baseline_parquet)
                .join(pl.scan_parquet(candidate_parquet), on="id", how="inner", suffix="_candidate")
                .select(pl.len().alias("matched_rows"))
                .collect(engine="streaming")
            )
            return {"matched_rows": int(joined.item(0, "matched_rows")), "join_key": "id"}

        results.append(_measure("parquet_keyed_join", join))

        def end_to_end() -> dict[str, object]:
            report = run_investigation_from_sources(
                SourceInvestigationRequest(
                    operation="compare",
                    datasets=(
                        DatasetSource(path=baseline_csv, dataset_id="benchmark-before"),
                        DatasetSource(path=candidate_csv, dataset_id="benchmark-after"),
                    ),
                    comparison_options=ComparisonOptions(key_columns=("id",), example_limit=10),
                )
            )
            return {
                "analysis_status": report.analysis_status.value,
                "stage_count": len(report.stages),
                "finding_count": len(report.findings),
                "summary": report.summary.model_dump(mode="json"),
            }

        results.append(_measure("end_to_end_keyed_investigation", end_to_end))

        return {
            "rows_per_dataset": rows,
            "payload_width_characters": payload_width,
            "column_count": 4,
            "columns": ["id", "category", "amount", "description"],
            "baseline_csv_bytes": baseline_bytes,
            "candidate_csv_bytes": candidate_bytes,
            "operations": results,
        }


def _output_path(requested: Path | None, run_id: str) -> Path:
    if requested:
        return requested
    return Path(__file__).parent / "results" / f"benchmark-{run_id}.json"


def _git_revision() -> str | None:
    repository_root = Path(__file__).resolve().parents[3]
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repository_root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", nargs="+", type=int, default=[100_000])
    parser.add_argument(
        "--payload-width",
        type=int,
        default=0,
        help="extra deterministic characters per row to scale CSV file size",
    )
    parser.add_argument("--output", type=Path, help="write JSON results to this path")
    args = parser.parse_args(argv)
    if any(rows < 1 for rows in args.rows) or args.payload_width < 0:
        parser.error("row counts must be positive and payload width cannot be negative")
    run_id = uuid.uuid4().hex
    started = datetime.now(UTC)
    payload: dict[str, object] = {
        "schema_version": 1,
        "run_id": run_id,
        "started_at_utc": started.isoformat(),
        "environment": {
            "python": platform.python_version(),
            "polars": pl.__version__,
            "traceiq_core": _package_version("traceiq-core"),
            "platform": platform.platform(),
            "processor": platform.processor() or None,
            "logical_cpu_count": os.cpu_count(),
            "physical_memory_bytes": _physical_memory_bytes(),
            "git_revision": _git_revision(),
        },
        "methodology": {
            "generation": (
                "deterministic integer formulas; CSV generation excluded from operation timing"
            ),
            "memory_metric": "sampled process working set; 10 ms interval where supported",
            "cache_state": "operating-system file cache is uncontrolled",
        },
        "workloads": [_benchmark(rows, args.payload_width) for rows in args.rows],
    }
    destination = _output_path(args.output, run_id)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(destination)


if __name__ == "__main__":
    main()
