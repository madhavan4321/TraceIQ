"""FastAPI routes that delegate all analysis to traceiq-core."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from traceiq.models import (
    AnalysisStage,
    AnalysisStageStatus,
    ComparisonOptions,
    DatasetSource,
    InvestigationReport,
    SourceInvestigationRequest,
)
from traceiq.reporting.assembly import run_investigation_from_sources
from traceiq.storage.reports import (
    DuplicateReportIdError,
    ReportNotFoundError,
    ReportStore,
    ReportStoreError,
)


def _default_report_db_path() -> Path:
    if os.name == "nt":
        data_root = Path(
            os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        )
    else:
        data_root = Path(
            os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
        )
    return data_root / "TraceIQ" / "reports.sqlite3"


def _configured_max_upload_bytes() -> int:
    raw_value = os.environ.get("TRACEIQ_MAX_UPLOAD_BYTES", str(100 * 1024 * 1024))
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise RuntimeError("TRACEIQ_MAX_UPLOAD_BYTES must be a positive integer") from exc
    if value < 1:
        raise RuntimeError("TRACEIQ_MAX_UPLOAD_BYTES must be a positive integer")
    return value


MAX_UPLOAD_BYTES = _configured_max_upload_bytes()
REPORT_DB_PATH = (
    Path(os.environ["TRACEIQ_REPORT_DB"])
    if os.environ.get("TRACEIQ_REPORT_DB")
    else _default_report_db_path()
)

app = FastAPI(
    title="TraceIQ API",
    version="0.1.0",
    description="HTTP access to TraceIQ core investigations and saved reports.",
)


@app.get("/health")
def health() -> dict[str, str]:
    """Return a simple process health response without opening the report database."""
    return {"status": "ok"}


@app.post("/v1/inspect", response_model=InvestigationReport)
async def inspect_csv(
    file: Annotated[UploadFile, File(description="CSV dataset to inspect.")],
    persist: Annotated[bool, Form(description="Save the resulting report.")] = False,
) -> InvestigationReport:
    """Profile an uploaded CSV and return the core investigation report."""
    with tempfile.TemporaryDirectory(prefix="traceiq-api-") as temp_dir:
        path = Path(temp_dir) / "dataset.csv"
        name = _safe_upload_name(file.filename)
        try:
            await _stage_upload(file, path)
            request = SourceInvestigationRequest(
                operation="inspect",
                datasets=(DatasetSource(path=path, name=name),),
            )
            report = await run_in_threadpool(run_investigation_from_sources, request)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        finally:
            await file.close()

    _reject_invalid_csv_report(report)
    _persist_report(report, persist)
    return report


@app.post("/v1/compare", response_model=InvestigationReport)
async def compare_csv(
    baseline: Annotated[UploadFile, File(description="Baseline CSV dataset.")],
    candidate: Annotated[UploadFile, File(description="Candidate CSV dataset.")],
    key_columns: Annotated[
        list[str] | None,
        Form(description="Comparison key column. Repeat this field for composite keys."),
    ] = None,
    persist: Annotated[bool, Form(description="Save the resulting report.")] = False,
) -> InvestigationReport:
    """Compare uploaded CSVs using keyed or keyless core record comparison."""
    try:
        with tempfile.TemporaryDirectory(prefix="traceiq-api-") as temp_dir:
            root = Path(temp_dir)
            baseline_path = root / "baseline.csv"
            candidate_path = root / "candidate.csv"
            try:
                await _stage_upload(baseline, baseline_path)
                await _stage_upload(candidate, candidate_path)
                request = SourceInvestigationRequest(
                    operation="compare",
                    datasets=(
                        DatasetSource(
                            path=baseline_path,
                            name=_safe_upload_name(baseline.filename),
                        ),
                        DatasetSource(
                            path=candidate_path, name=_safe_upload_name(candidate.filename)
                        ),
                    ),
                    comparison_options=ComparisonOptions(key_columns=tuple(key_columns or ())),
                )
                report = await run_in_threadpool(run_investigation_from_sources, request)
            finally:
                await baseline.close()
                await candidate.close()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    _reject_invalid_csv_report(report)
    _persist_report(report, persist)
    return report


@app.get("/v1/reports/{report_id}", response_model=InvestigationReport)
def get_report(report_id: str) -> InvestigationReport:
    """Retrieve a saved report by its exact ID."""
    try:
        return ReportStore(REPORT_DB_PATH).get(report_id)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ReportStoreError as exc:
        raise HTTPException(status_code=500, detail="Report storage is unavailable") from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail="Report storage is unavailable") from exc


async def _stage_upload(upload: UploadFile, destination: Path) -> int:
    """Copy one upload in bounded chunks and enforce the per-file size limit."""
    total_bytes = 0
    with destination.open("wb") as output:
        while chunk := await upload.read(1024 * 1024):
            total_bytes += len(chunk)
            if total_bytes > MAX_UPLOAD_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"Uploaded CSV exceeds the {MAX_UPLOAD_BYTES}-byte file limit",
                )
            output.write(chunk)
    return total_bytes


def _safe_upload_name(filename: str | None) -> str:
    name = (filename or "dataset.csv").replace("\\", "/").rsplit("/", maxsplit=1)[-1]
    return name.strip() or "dataset.csv"


def _reject_invalid_csv_report(report: InvestigationReport) -> None:
    invalid_csv_errors = {"CsvEncodingError", "MalformedCsvError", "CsvSourceChangedError"}
    failed_profiles = [
        stage
        for stage in report.stages
        if stage.stage == AnalysisStage.PROFILE
        and stage.status == AnalysisStageStatus.FAILED
        and stage.error_code in invalid_csv_errors
    ]
    if failed_profiles:
        message = "; ".join(
            stage.message or stage.error_code or "Invalid CSV" for stage in failed_profiles
        )
        raise HTTPException(status_code=422, detail=message)


def _persist_report(report: InvestigationReport, persist: bool) -> None:
    if not persist:
        return
    try:
        ReportStore(REPORT_DB_PATH).save(report)
    except DuplicateReportIdError as exc:
        raise HTTPException(status_code=409, detail="Report ID already exists") from exc
    except ReportStoreError as exc:
        raise HTTPException(status_code=500, detail="Report storage is unavailable") from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail="Report storage is unavailable") from exc


def main() -> None:
    """Run the API with Uvicorn."""
    import uvicorn

    uvicorn.run("traceiq_api.main:app", host="127.0.0.1", port=8000)
