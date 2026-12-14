# Dataset snapshot lifecycle

## Core storage milestone

`traceiq.storage.DatasetStore` is the core-owned persistence boundary for CSV snapshots.
It stores uploaded file bytes under generated or validated dataset IDs, records byte size,
SHA-256, display name, format, and creation time, and supports add, get, list, and delete.
Snapshot copying and UTF-8 validation are chunked so the store does not need to
materialize a full CSV in memory. The store records byte size and SHA-256 from the bytes it
captures, and rejects a source that changes during capture. Duplicate IDs are rejected
without replacing an existing snapshot.

The store records bytes and metadata; it does not profile or parse CSVs. Investigations
continue through the existing core reporting APIs, which validate and analyze the stored
snapshot path and expected content hash. Local filesystem paths remain storage details;
interfaces should identify datasets by dataset ID.

## Follow-on integration

The API can later add routes to upload snapshots into `DatasetStore`, list and delete
stored datasets, and run inspect/compare requests by dataset ID. The current API uploads
files to temporary paths, so it does not yet use this store. Retention policies, access
control, and multi-user ownership also remain outside this core storage milestone.
