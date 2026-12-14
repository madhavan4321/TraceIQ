# TraceIQ API

The FastAPI service exposes TraceIQ core investigations over multipart CSV uploads.
The API delegates profiling, schema comparison, record comparison, report assembly, and
report persistence to `traceiq-core`.

## Install and run

From a TraceIQ checkout on Windows, install the core and API packages in editable mode:

```cmd
py -m pip install -e . -e apps\api
```

When the distributions are published, install `traceiq-api`; its dependency installs
`traceiq-core` as well. Start the local development server with:

```cmd
uvicorn traceiq_api.main:app --host 127.0.0.1 --port 8000
```

The interactive OpenAPI page is available at `http://127.0.0.1:8000/docs`.

## Routes

- `GET /health` returns `{ "status": "ok" }`.
- `POST /v1/inspect` accepts multipart field `file` and optional boolean `persist`.
- `POST /v1/compare` accepts multipart files `baseline` and `candidate`, optional
  repeated `key_columns` fields for a composite key, and optional boolean `persist`.
  Omitting `key_columns` selects keyless multiset comparison.
- `GET /v1/reports/{report_id}` retrieves a previously persisted report.

Example inspection:

```cmd
curl -F "file=@C:\Data\orders.csv" http://127.0.0.1:8000/v1/inspect
```

Example composite-key comparison with persistence:

```cmd
curl -F "baseline=@C:\Data\old.csv" -F "candidate=@C:\Data\new.csv" -F "key_columns=account_id" -F "key_columns=order_id" -F "persist=true" http://127.0.0.1:8000/v1/compare
```

Successful responses contain the serialized core `InvestigationReport`. Uploads are
staged to temporary CSV files and removed after the request. The service never stores
dataset snapshots. The per-file upload limit defaults to 100 MiB and can be configured
with `TRACEIQ_MAX_UPLOAD_BYTES`.

Set `TRACEIQ_REPORT_DB` to choose the SQLite report database. The default on Windows is
`%LOCALAPPDATA%\TraceIQ\reports.sqlite3`. Reports are saved only when `persist=true`;
report IDs are unique, and saving a duplicate ID is rejected. Data-quality or source
failures that the core assembles as a partial report remain report data; CSV encoding,
parsing, and source-change failures map to HTTP 422. Oversized uploads return 413,
missing reports return 404, duplicate report IDs return 409, and other report database
errors return 500.
