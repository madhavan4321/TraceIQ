"""FastAPI routes that delegate all analysis to traceiq-core."""

from __future__ import annotations

import os
import tempfile
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from traceiq.models import (
    AnalysisStage,
    AnalysisStageStatus,
    ComparisonOptions,
    DatasetMetadata,
    DatasetSource,
    InvestigationReport,
    InvestigationRequest,
    SourceInvestigationRequest,
)
from traceiq.reporting.assembly import run_investigation, run_investigation_from_sources
from traceiq.storage import (
    DatasetNotFoundError,
    DatasetSourceError,
    DatasetStore,
    DatasetStoreError,
    DuplicateDatasetIdError,
)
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
DATA_STORE_DIR = (
    Path(os.environ["TRACEIQ_DATA_DIR"])
    if os.environ.get("TRACEIQ_DATA_DIR")
    else (
        Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        if os.name == "nt"
        else Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    )
    / "TraceIQ"
    / "datasets"
)


class DatasetSnapshotResponse(BaseModel):
    """Public dataset metadata; local snapshot paths are never exposed."""

    dataset_id: str
    name: str
    format: str
    size_bytes: int
    content_sha256: str
    created_at: datetime


class DatasetInspectRequest(BaseModel):
    persist: bool = False


class DatasetComparisonRequest(BaseModel):
    baseline_dataset_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_-]{1,128}$")
    candidate_dataset_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_-]{1,128}$")
    key_columns: list[str] = Field(default_factory=list)
    persist: bool = False

app = FastAPI(
    title="TraceIQ API",
    version="0.1.0",
    description="HTTP access to TraceIQ core investigations and saved reports.",
)
_INVESTIGATION_LOCK = threading.Lock()


@app.get("/health")
def health() -> dict[str, str]:
    """Return a simple process health response without opening the report database."""
    return {"status": "ok"}


@app.post("/v1/datasets", response_model=DatasetSnapshotResponse, status_code=201)
async def add_dataset(
    file: Annotated[UploadFile, File(description="CSV dataset to store.")],
    dataset_id: Annotated[str | None, Form()] = None,
    name: Annotated[str | None, Form()] = None,
) -> DatasetSnapshotResponse:
    """Capture an uploaded CSV as an immutable, reusable dataset snapshot."""
    with tempfile.TemporaryDirectory(prefix="traceiq-api-") as temp_dir:
        staged_path = Path(temp_dir) / "upload.csv"
        try:
            await _stage_upload(file, staged_path)
            store = await run_in_threadpool(DatasetStore, DATA_STORE_DIR)
            metadata = await run_in_threadpool(
                store.add_csv,
                staged_path,
                dataset_id=dataset_id,
                name=name or _safe_upload_name(file.filename),
            )
        except HTTPException:
            raise
        except DuplicateDatasetIdError as exc:
            raise HTTPException(status_code=409, detail="Dataset ID already exists") from exc
        except DatasetSourceError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except DatasetStoreError as exc:
            if (
                "dataset_id must contain" in str(exc)
                or "Dataset name must not be empty" in str(exc)
            ):
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            raise HTTPException(status_code=500, detail="Dataset storage is unavailable") from exc
        finally:
            await file.close()
    return _dataset_response(metadata)


@app.get("/v1/datasets", response_model=list[DatasetSnapshotResponse])
def list_datasets() -> list[DatasetSnapshotResponse]:
    try:
        return [_dataset_response(item) for item in DatasetStore(DATA_STORE_DIR).list()]
    except DatasetStoreError as exc:
        status = 422 if "dataset_id must contain" in str(exc) else 500
        detail = str(exc) if status == 422 else "Dataset storage is unavailable"
        raise HTTPException(status_code=status, detail=detail) from exc


@app.get("/v1/datasets/{dataset_id}", response_model=DatasetSnapshotResponse)
def get_dataset(dataset_id: str) -> DatasetSnapshotResponse:
    try:
        return _dataset_response(DatasetStore(DATA_STORE_DIR).get(dataset_id))
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatasetStoreError as exc:
        raise HTTPException(status_code=422 if "dataset_id must contain" in str(exc) else 500,
                            detail=str(exc) if "dataset_id must contain" in str(exc)
                            else "Dataset storage is unavailable") from exc


@app.delete("/v1/datasets/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: str) -> None:
    try:
        DatasetStore(DATA_STORE_DIR).delete(dataset_id)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatasetStoreError as exc:
        raise HTTPException(status_code=422 if "dataset_id must contain" in str(exc) else 500,
                            detail=str(exc) if "dataset_id must contain" in str(exc)
                            else "Dataset storage is unavailable") from exc


@app.post("/v1/datasets/{dataset_id}/inspect", response_model=InvestigationReport)
async def inspect_stored_dataset(
    dataset_id: str,
    body: Annotated[DatasetInspectRequest | None, Body()] = None,
) -> InvestigationReport:
    try:
        store = await run_in_threadpool(DatasetStore, DATA_STORE_DIR)
        dataset = await run_in_threadpool(store.get, dataset_id)
        request = InvestigationRequest(operation="inspect", datasets=(dataset,))
        report = await run_in_threadpool(
            _run_serialized, lambda: run_investigation(request)
        )
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatasetStoreError as exc:
        status = 422 if "dataset_id must contain" in str(exc) else 500
        detail = str(exc) if status == 422 else "Dataset storage is unavailable"
        raise HTTPException(status_code=status, detail=detail) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _persist_report(report, body.persist if body else False)
    return report


@app.post("/v1/dataset-comparisons", response_model=InvestigationReport)
async def compare_stored_datasets(body: DatasetComparisonRequest) -> InvestigationReport:
    try:
        store = await run_in_threadpool(DatasetStore, DATA_STORE_DIR)
        baseline = await run_in_threadpool(store.get, body.baseline_dataset_id)
        candidate = await run_in_threadpool(store.get, body.candidate_dataset_id)
        request = InvestigationRequest(
            operation="compare",
            datasets=(baseline, candidate),
            comparison_options=ComparisonOptions(key_columns=tuple(body.key_columns)),
        )
        report = await run_in_threadpool(
            _run_serialized, lambda: run_investigation(request)
        )
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatasetStoreError as exc:
        raise HTTPException(status_code=500, detail="Dataset storage is unavailable") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _persist_report(report, body.persist)
    return report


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
            report = await run_in_threadpool(
                _run_serialized, lambda: run_investigation_from_sources(request)
            )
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
                report = await run_in_threadpool(
                    _run_serialized, lambda: run_investigation_from_sources(request)
                )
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


def _run_serialized[ResultT](operation: Callable[[], ResultT]) -> ResultT:
    """Limit this API process to one active core investigation at a time."""
    with _INVESTIGATION_LOCK:
        return operation()


def _safe_upload_name(filename: str | None) -> str:
    name = (filename or "dataset.csv").replace("\\", "/").rsplit("/", maxsplit=1)[-1]
    return name.strip() or "dataset.csv"


def _dataset_response(metadata: DatasetMetadata) -> DatasetSnapshotResponse:
    return DatasetSnapshotResponse(
        dataset_id=metadata.dataset_id,
        name=metadata.name,
        format=metadata.format.value,
        size_bytes=metadata.size_bytes,
        content_sha256=metadata.content_sha256,
        created_at=metadata.created_at,
    )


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
