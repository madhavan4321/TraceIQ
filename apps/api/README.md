# TraceIQ API

The FastAPI service exposes TraceIQ core investigations over multipart CSV uploads and
persisted dataset snapshots. The API delegates profiling, schema comparison, record
comparison, report assembly, and report persistence to `traceiq-core`.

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

This release is intended for single-user local use. The documented server binds to
`127.0.0.1`; the API has no authentication or per-user ownership. Do not bind it to a
LAN or public interface. Anyone with local access to the API can use all stored datasets
and reports. Core investigations run one at a time per API process; keep Uvicorn at its
default single worker. There is no aggregate dataset-store quota. See the
[local deployment security decision](../../docs/design/local-deployment-security.md).

## Routes

- `GET /health` returns `{ "status": "ok" }`.
- `POST /v1/inspect` accepts multipart field `file` and optional boolean `persist`.
- `POST /v1/compare` accepts multipart files `baseline` and `candidate`, optional
  repeated `key_columns` fields for a composite key, and optional boolean `persist`.
  Omitting `key_columns` selects keyless multiset comparison.
- `GET /v1/reports/{report_id}` retrieves a previously persisted report.
- `POST /v1/datasets` stores an uploaded CSV snapshot. Multipart fields are `file`
  (required), `dataset_id` (optional; generated when omitted), and `name` (optional;
  defaults to the uploaded filename).
- `GET /v1/datasets` lists stored dataset metadata.
- `GET /v1/datasets/{dataset_id}` returns metadata for one stored dataset.
- `POST /v1/datasets/{dataset_id}/inspect` runs a core investigation against a stored
  snapshot. Its optional JSON body is `{ "persist": false }`.
- `POST /v1/dataset-comparisons` compares two stored snapshots. Its JSON body accepts
  `baseline_dataset_id`, `candidate_dataset_id`, optional `key_columns` (an array; an
  empty array selects keyless multiset comparison), and optional `persist`.
- `DELETE /v1/datasets/{dataset_id}` removes a stored dataset and its snapshot.

Example inspection:

```cmd
curl -F "file=@C:\Data\orders.csv" http://127.0.0.1:8000/v1/inspect
```

Store a dataset and inspect it later:

```cmd
curl -F "file=@C:\Data\orders.csv" -F "dataset_id=orders-2026" http://127.0.0.1:8000/v1/datasets
curl -H "Content-Type: application/json" -d "{\"persist\":false}" http://127.0.0.1:8000/v1/datasets/orders-2026/inspect
```

Compare stored datasets using a composite key:

```cmd
curl -H "Content-Type: application/json" -d "{\"baseline_dataset_id\":\"orders-old\",\"candidate_dataset_id\":\"orders-new\",\"key_columns\":[\"account_id\",\"order_id\"],\"persist\":false}" http://127.0.0.1:8000/v1/dataset-comparisons
```

Example composite-key comparison with persistence:

```cmd
curl -F "baseline=@C:\Data\old.csv" -F "candidate=@C:\Data\new.csv" -F "key_columns=account_id" -F "key_columns=order_id" -F "persist=true" http://127.0.0.1:8000/v1/compare
```

Successful investigation responses contain the serialized core `InvestigationReport`.
Direct investigation uploads are staged to temporary CSV files and removed after the
request. Persistent dataset uploads are captured as immutable snapshots under the
configured data directory. Dataset metadata responses omit the server-local snapshot
path. The per-file upload limit defaults to 100 MiB and can be configured with
`TRACEIQ_MAX_UPLOAD_BYTES`, which must be a positive integer number of bytes.

Set `TRACEIQ_REPORT_DB` to choose the SQLite report database. The default on Windows is
`%LOCALAPPDATA%\TraceIQ\reports.sqlite3`. Set `TRACEIQ_DATA_DIR` to choose the persistent
dataset store directory. Its default is `%LOCALAPPDATA%\TraceIQ\datasets` on Windows
and `$XDG_DATA_HOME/TraceIQ/datasets` (or `~/.local/share/TraceIQ/datasets`) elsewhere.
Reports are saved only when `persist=true`;
report IDs are unique, and saving a duplicate ID is rejected. Data-quality or source
failures that the core assembles as a partial report remain report data; CSV encoding,
parsing, and source-change failures map to HTTP 422. Oversized uploads return 413,
missing reports or datasets return 404, duplicate report or dataset IDs return 409,
invalid CSV uploads return 422, and other storage errors return 500.
