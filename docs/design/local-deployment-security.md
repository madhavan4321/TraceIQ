# Local deployment and security decision

**Status:** Decision for the current release scope
**Reviewed:** 2026-12-14

## Deployment target

TraceIQ is supported as a single-user, local application for this release. The API's
documented launch commands bind to `127.0.0.1`, and the web development server proxies
API requests locally. Do not expose the API or web server on a LAN, public network, or
reverse proxy. The API has no authentication, authorization, or per-user dataset
ownership.

The local operating-system account is the trust boundary. Anyone or any local process
with access to the API can inspect, compare, and delete every dataset and report in the
configured stores. Changing to an internal or multi-user deployment requires a new
security decision and appropriate access controls before exposure.

## Storage and retention

- Dataset snapshots and their metadata remain stored until a user deletes the dataset.
- Persisted reports remain in the configured SQLite database; the API has no report
  deletion or automatic expiration route.
- Defaults use per-user application-data locations. A custom `TRACEIQ_DATA_DIR` or
  `TRACEIQ_REPORT_DB` must be writable and protected for the local account.
- To back up consistently, stop the API first, then copy the report database and the
  complete dataset store directory (including its SQLite metadata database and
  `snapshots` directory). Restore those paths before restarting the API.
- There is no aggregate storage quota. The API enforces a per-file upload limit of 100
  MiB by default; `TRACEIQ_MAX_UPLOAD_BYTES` overrides it and must be a positive integer.
  Monitor free disk space.

## Request and browser boundaries

- The API exposes `/health` and the investigation, report, and dataset routes to local
  callers without credentials.
- The current API does not configure CORS. Keep the web app and API behind the same
  local origin/proxy unless a reviewed deployment change adds an explicit origin policy.
- The API serializes core investigations to one active analysis per process. The
  documented Uvicorn command uses one worker; each additional worker has its own slot.
  Keep the default single worker and avoid parallel large uploads because queued request
  bodies still use temporary disk space.
- The approximately 100 MiB-per-file benchmark used close to 1 GiB of process working
  set. Smaller requests may use less, but multi-investigation concurrency has not been
  benchmarked.
- Public dataset metadata excludes server-local snapshot paths.

## Operational scope

This decision supports local development and personal use. It does not claim production
readiness for shared or remote service. Before changing that scope, define identities,
dataset/report ownership, CORS origins, retention, storage isolation, concurrency, disk
capacity, secret handling, and backup/restore expectations. Add and test the resulting
controls before binding to a non-loopback interface.
