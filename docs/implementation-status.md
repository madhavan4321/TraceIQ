# TraceIQ implementation status

Last reviewed: 2026-12-14

## Scope and progress

The repository contains a CLI implementation plan, but it does not define a complete
product roadmap for the API, web app, deployment, or production operations. The estimate
below is therefore a working estimate for the currently implemented core, CLI, API, web
interface, and reusable dataset workflows. It is not a committed release forecast.

**Estimated progress: about 95%** toward that inferred product scope. Core product
workflows are implemented. Remaining work is primarily performance evidence, operational
hardening, documentation alignment, and any deployment or access-control requirements
that are later established.

## Implemented

### Core package

- Independently installable `traceiq-core` package with typed investigation models.
- Source capture and integrity checks, profiling, schema comparison, keyed record
  comparison, and keyless multiset comparison.
- Structured findings with severity, evidence, affected columns, counts, bounded
  examples, and typed provenance in assembled reports.
- Explicit completed, failed, and skipped investigation stages.
- Atomic JSON report persistence and SQLite report storage with duplicate-ID handling.
- Durable dataset snapshot storage with metadata, content hashing, CSV capture, and
  list/get/delete operations.
- CSV work is staged to Parquet for multi-stage investigations.

### CLI

- Independently installable Typer/Rich package with `inspect`, `compare`, and `report`
  commands.
- JSON and human-readable output, composite keys, opt-in persistence, and documented
  exit codes.

### API

- FastAPI endpoints for direct CSV inspect/compare and report retrieval.
- Persistent dataset upload, list, detail, delete, inspect-by-ID, and compare-by-ID
  endpoints backed by `traceiq-core`.
- Public dataset responses omit server-local snapshot paths; upload size limits and
  storage/error status mapping are implemented.

### Web app

- React interface for direct inspect/compare, report retrieval, and persistent dataset
  storage and library management.
- Users can upload/store snapshots, refresh and browse the library, inspect saved
  datasets, compare saved IDs, and delete snapshots.
- API client and UI tests cover the saved-dataset workflows.

## Verification completed

- Python full suite: **183 passed**, with one upstream Starlette/httpx deprecation
  warning.
- Ruff: passed. The command printed access-denied warnings while scanning existing
  temporary directories, but reported all checks passed.
- Web tests: **15 passed** across 2 test files.
- Web production build: passed with TypeScript compilation and Vite bundling.
- `git diff --check`: passed for the reviewed web changes.

## Optimization and completion opportunities

### Priority 1: measure the core's memory and reread costs

- Run and document repeatable benchmarks for CSV snapshot capture, downstream Parquet
  rereads, group-by operations, and joins at representative file sizes.
- Record peak memory and elapsed time, then set practical size or concurrency guidance
  based on measured behavior.
- Review whether repeated `DatasetStore` construction and metadata reads need caching
  after profiling; preserve snapshot integrity and cross-process correctness.

### Priority 2: harden API operations

- Define authentication, authorization, and per-user dataset ownership before exposing
  the service beyond a trusted local environment.
- Define retention and cleanup policies for persisted snapshots and reports.
- Add request-level concurrency limits and storage capacity controls if the API will
  serve multiple users or large uploads.
- Add deployment guidance for secrets, persistent volumes, backups, CORS, health checks,
  and database migration/restore procedures where applicable.

### Priority 3: finish documentation and release checks

- Align the root README and implementation plan with the shipped CLI, API, web, and
  dataset-store capabilities.
- Add end-to-end operational instructions for configuring `TRACEIQ_DATA_DIR`,
  `TRACEIQ_REPORT_DB`, and `TRACEIQ_MAX_UPLOAD_BYTES` across supported environments.
- Decide whether browser/API deployment, authentication, and production support are part
  of the release target; the current implementation plan does not specify these goals.
- Run the complete release checklist on a clean checkout and verify installation of
  each independently installable package.

## Current verification note

The API and web persistent-dataset changes have been reviewed and staged as separate
milestones. Their commits and remote verification are tracked in Git history after the
milestone commits are created.
