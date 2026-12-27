# TraceIQ

TraceIQ is an open-source data forensics and drift intelligence platform. The Python core provides shared investigation contracts and analysis for the independently installable CLI and REST API; the React web application uses the API.

## Current capabilities

The shared Python core profiles CSV datasets, compares schemas and records, assembles
investigation reports, serializes them as JSON, and persists reports and reusable dataset
snapshots. The CLI supports inspect, compare, and report workflows. The API exposes
direct investigations and persistent dataset lifecycle routes. The web app supports
direct investigations and storing, browsing, inspecting, comparing, and deleting saved
datasets. See the [implementation status](docs/implementation-status.md) and
[next-steps plan](docs/traceiq-next-steps.md). The current security scope is
[single-user local use](docs/design/local-deployment-security.md).

## Development setup

Requires Python 3.13 or newer. From the repository root, create a virtual environment and install the core with development tools:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]" -e apps\cli -e "apps\api[test]"
python -m pytest -p no:cacheprovider
python -m ruff check .
```

Install and verify the web app:

```powershell
cd apps\web
npm ci
npm test
npm run build
```

For component-specific install and run instructions, see the [CLI README](apps/cli/README.md),
[API README](apps/api/README.md), and [web README](apps/web/README.md). Configure
`TRACEIQ_DATA_DIR`, `TRACEIQ_REPORT_DB`, and `TRACEIQ_MAX_UPLOAD_BYTES` on the API process
to select persistent dataset storage, report storage, and the request upload limit.

## Design notes

- The core distribution is named `traceiq-core` and imports as `traceiq`; CLI and API packages depend on it rather than copying analysis logic.
- Public report models carry analysis facts and structured evidence, not terminal or web formatting instructions.
- `traceiq.ingestion.profile_csv(path)` profiles UTF-8 CSV files (including UTF-8 BOM), reports row/column counts, logical column types, null counts/percentages, and duplicate rows.
- Duplicate counts mean excess occurrences: three identical rows contribute two duplicates. Duplicate detection is independent of row order; null values compare equal.
- Profiling uses Polars lazy scans and streaming collections, but exact duplicate counting groups distinct rows and may require significant memory for high-cardinality datasets.
- Multi-stage investigations validate UTF-8/hash incrementally, parse each source CSV once into temporary Parquet, then run profile/schema/record queries against lazy Parquet scans. This limits repeated CSV parsing and full Python-side materialization, at the cost of temporary disk space, Parquet write/read I/O, and memory for exact joins/grouping. Temporary staged files are discarded after the report is assembled.
- When an expected snapshot SHA-256 is supplied, the staging helper verifies it during its incremental UTF-8 validation pass before analysis.
- CSV parsing errors and invalid UTF-8 raise typed ingestion errors instead of silently discarding data.
- Logical types use a finite shared vocabulary. Schema comparison is case-sensitive by column name and ignores column order.
- Schema findings distinguish added, removed, and type-changed columns. Type-change compatibility is classified conservatively; date-to-datetime requires an explicit policy, and unverified conversions are never described as safe.
- Findings carry severity, affected columns, counts, and evidence. Example payloads are bounded by a configurable per-finding limit.
- Investigation reports and persistent dataset snapshot metadata are stored in SQLite. Snapshot CSV bytes are kept in the core dataset store; the API and web app expose that lifecycle by dataset ID.

Schema comparison accepts the shared profiles:

```python
from traceiq.comparison.schema import compare_schemas
from traceiq.models import SchemaComparisonInput

result = compare_schemas(SchemaComparisonInput(baseline=old_profile, candidate=new_profile))
```
