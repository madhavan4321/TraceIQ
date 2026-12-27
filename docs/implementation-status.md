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

- Clean-checkout package install built and installed `traceiq-core`, `traceiq-cli`, and
  `traceiq-api`; the `traceiq` command starts and displays help.
- Clean-checkout Python suite: **174 passed**. The working tree's expanded suite also
  passed **184 tests**, including an untracked sample-dataset QA test pack.
- Ruff: passed.
- Clean web install: `npm ci` completed with zero reported vulnerabilities; web tests
  passed (**15 tests across 2 files**) and the production build passed.
- The API test extra now installs `httpx2`, which current Starlette `TestClient` uses.
- API core investigations are serialized to one active analysis per process; the
  concurrency behavior has a unit test.
- Two repeatable benchmark runs used 100,000 rows and 102,867,921 bytes per CSV. Full
  keyed investigation peaks were approximately 968 MB and 997 MB working set on an
  8 GiB machine. Results and methodology are in
  [`benchmarks/README.md`](../packages/traceiq-core/benchmarks/README.md).
- `git diff --check` passed for the reviewed changes.

## Optimization and completion opportunities

### Priority 1: extend core memory and reread measurements

- The benchmark harness measures CSV capture, Parquet staging and rereads, group-by,
  keyed join, and end-to-end investigation. Two runs at about 100 MB per CSV are
  recorded. The 500 MB and 1 GB tiers were not run because the 100 MB tier already used
  close to 1 GB of process working set.
- Do not infer limits for larger files or concurrent investigations from those runs.
  Repeat on a higher-memory machine before setting broader capacity guarantees.
- Review whether repeated `DatasetStore` construction and metadata reads need caching
  after profiling; preserve snapshot integrity and cross-process correctness.

### Priority 2: keep API within the documented local-use boundary

- The current release scope is single-user local use. The API binds to loopback by
  default and has no authentication, authorization, or per-user ownership; remote or
  shared deployment is out of scope until separately designed.
- Snapshots remain until explicitly deleted; reports remain in SQLite without automatic
  expiry. Backups require stopping the API and copying the report database and complete
  dataset store directory.
- Uploads default to a 100 MiB per-file limit. There is no aggregate disk quota. Core
  investigations are serialized to one active analysis per API process; near-limit
  requests should use the default single worker and avoid parallel uploads.
- The full local deployment decision and operational boundaries are in
  [`local-deployment-security.md`](design/local-deployment-security.md).
- If the service needs LAN, internal-team, or public access, authentication, ownership,
  CORS, quotas, retention automation, and concurrency controls become release work.

### Priority 3: complete any scope expansion and release packaging

- Root, CLI, API, web, lifecycle, and status documentation now reflects implemented
  features and environment settings. The clean-checkout verification is recorded above.
- Production deployment, published package releases, and stronger multi-user security
  remain outside the local-use scope and require a separate target decision.

## Current verification note

Persistent-dataset API and web changes were committed separately as `e1e98bf` and
`296224f`, then pushed to `origin/main`. The status and optimization roadmap was committed
as `b1bb07b`. Local `main` and `origin/main` were verified at that commit.
