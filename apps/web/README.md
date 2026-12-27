# TraceIQ Web

The TraceIQ web app is a React interface for the TraceIQ REST API. It supports CSV
profiling, keyed or keyless comparisons, retrieval of saved reports, and management of
persistent dataset snapshots. The browser renders reports returned by the API;
investigation logic remains in `traceiq-core`.

## Run locally

Start the API in one terminal from the repository root:

```cmd
uvicorn traceiq_api.main:app --host 127.0.0.1 --port 8000
```

In another terminal, install and run the web package:

```cmd
cd apps\web
npm install
npm run dev
```

Open the address printed by Vite. During development, Vite proxies `/v1` requests to
`http://127.0.0.1:8000`. To point the app at another API origin, create an `.env.local`
file with:

```text
VITE_API_BASE_URL=http://localhost:8000
```

The current release is intended for local use. It has no authentication or per-user
dataset ownership, so do not expose the API or web server on a LAN or public network.
Remote hosting requires a separate security decision, access controls, and an explicit
same-origin proxy or CORS policy before exposure. See the
[local deployment security decision](../../docs/design/local-deployment-security.md).

## Use

- **Inspect** uploads one CSV and returns its profile, findings, stages, and evidence.
- **Compare** uploads baseline and candidate CSVs. Enter comma-separated key columns
  for keyed comparison, or leave the field empty for keyless multiset comparison.
- **Datasets** stores reusable CSV snapshots in the API's configured data directory,
  lists saved datasets, and lets you inspect or compare stored dataset IDs. Delete
  removes a snapshot from that library.
- **Open report** retrieves a saved report by report ID.
- Enable **Save report for later** to persist the result in the API's configured SQLite
  report store. Direct uploads from **Inspect** and **Compare** are temporary; uploads
  stored through **Datasets** remain available until deleted.

The report view includes the core's status, dataset profiles, stage outcomes, findings,
counts, evidence examples, and typed provenance. Partial reports keep their failed and
skipped stage context visible.

## Checks

```cmd
npm test
npm run build
```
