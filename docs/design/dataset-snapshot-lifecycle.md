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

## API and web integration (implemented)

The API stores uploaded snapshots in `DatasetStore`, lists and deletes datasets, and
runs inspect/compare investigations by dataset ID. The web app exposes these workflows
through its Datasets library. Direct inspect/compare uploads remain temporary. Public
metadata responses omit server-local snapshot paths.

Retention policies, access control, and multi-user ownership remain deployment-level
decisions. The current API is configured for local development by default; do not expose
it to other users until the deployment model and corresponding controls are defined.
