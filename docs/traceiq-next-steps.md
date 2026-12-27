# TraceIQ --- Next Steps Implementation Plan

**Prepared:** 14 December 2026\
**Basis:** `cli-implementation-plan.md`, `implementation-status.md`, and
the evaluation of those documents.

## 1. Objective

Move TraceIQ from a feature-complete implementation to a verified,
documented, and release-ready product.

The current status report estimates progress at **about 95%** across the
core package, CLI, API, web app, and reusable dataset workflows. Treat
this as an approximate feature-completion estimate, not a verified
release-readiness score: the remaining work includes performance
evidence, API security and operational decisions, documentation, and a
clean-checkout release test.

## Current implementation and verification status

Core analysis, the CLI, the API, the web interface, and persistent dataset
workflows are implemented. The web app can store, browse, inspect, compare,
and delete saved dataset snapshots through the API and shared core package.

Verification completed for the current implementation:

- Clean-checkout Python suite: **174 passed**. The working-tree suite also passed
  **184 tests**, including an untracked sample-dataset QA test pack.
- Ruff: passed.
- Fresh editable install built `traceiq-core`, `traceiq-cli`, and `traceiq-api`; the
  `traceiq` command displayed help.
- The API test extra installs current Starlette's `httpx2` TestClient dependency. Core
  investigations are limited to one active analysis per API process; unit coverage
  verifies serialization.
- Clean web install (`npm ci`): completed with 0 reported vulnerabilities; web suite
  passed (**15 tests across 2 files**) and production build passed.
- `git diff --check`: passed for the reviewed web changes.
- Two repeatable benchmark runs used 100,000 rows and 102,867,921 bytes per CSV. The
  end-to-end keyed investigation peaked at 967.5 MB and 996.9 MB working set on a
  machine with 8 GiB of physical memory. See the
  [benchmark report](../packages/traceiq-core/benchmarks/README.md) and its raw results.

Milestone commits are pushed to `origin/main`:

- `917f2f5` — CLI.
- `3e84bfb` — API foundation.
- `94feaf3` — web interface foundation.
- `755e9aa` — core dataset snapshot storage.
- `e1e98bf` — persistent dataset API endpoints.
- `296224f` — web dataset management.
- `b1bb07b` — implementation status and optimization roadmap.

The latest pushed commit is `b1bb07b`. This plan, benchmark harness/results, deployment
decision, and documentation alignment are current work and have not yet been committed.
The pre-existing `AGENTS.md` edits and sample-dataset QA pack remain separate.

## 2. Recommended order

  ------------------------------------------------------------------------------------------
  Priority          Workstream            Why it comes now                Completion
                                                                          evidence
  ----------------- --------------------- ------------------------------- ------------------
  P0                Establish repository  Confirmed on 14 December 2026.  Complete: pushed
                    and milestone state   Intended core, CLI, API, web,   commits verified;
                                          and status-document commits    unrelated work
                                          are on origin/main.            remains unstaged.

  P1                Benchmark core data   A reproducible harness and     100 MB tier
                    workflows             two ~100 MB-per-file runs are  measured twice;
                                          recorded. Larger tiers and      larger tiers and
                                          concurrency need more memory.   capacity guidance
                                                                          deferred.

  P1                Decide the API        Current release is scoped to   Local-only decision
                    deployment/security   single-user local use. Remote   recorded; no LAN or
                    target                access requires a new decision. public exposure.

  P1                Implement required    Local-use boundaries, retention, Decision record and
                    API hardening         backup guidance, upload limit,   local API docs; any
                                          and process-level analysis cap   remote-service
                                          are now documented.              controls deferred.

  P2                Align documentation   Core and component docs now     Root, component,
                                          describe shipped features and   lifecycle, status,
                                          local-use boundaries.           and next-steps docs
                                                                          updated.

  P2                Run release           A fresh clone passed package   Python/web checks,
                    verification          installation, tests, lint,     build, and CLI help
                                          and web build.                  verified; release
                                                                          tag not created.
  ------------------------------------------------------------------------------------------

## 3. Detailed implementation tasks

### Phase 0 --- Confirm repository state (complete)

**Verified:** Branch `main` is at `b1bb07b8a32de68a9355d385250f9764ececbeb6`,
matching `origin/main`. The CLI, API, web, dataset-storage, and documentation
milestones are committed and pushed. Unrelated working-tree changes remain
uncommitted and were excluded from those milestones.

### Phase 1 --- Benchmark core performance and memory

**Purpose:** Replace assumptions about scalability with measured
evidence.

**Status:** The reproducible harness and raw JSON results cover snapshot/hash capture,
CSV-to-Parquet staging, Parquet reread/profile, group-by, keyed join, and end-to-end
investigation. Two runs used 100,000 rows and 102,867,921 bytes per CSV; end-to-end
working-set peaks were 967.5 MB and 996.9 MB. The 500 MB and 1 GB tiers were deferred
because the measured tier approached 1 GB on an 8 GiB machine. Results and reproduction
steps are in [`benchmarks/README.md`](../packages/traceiq-core/benchmarks/README.md).
Do not use these two runs as production capacity guarantees; concurrency and larger
inputs remain unmeasured.

Benchmark the workflows explicitly identified in the status report: -
CSV snapshot capture. - CSV-to-Parquet staging and downstream Parquet
rereads. - Group-by operations. - Join operations. - A representative
end-to-end investigation using the above stages.

Suggested dataset tiers (adjust to the machine and realistic expected
usage): - Small: approximately 100 MB. - Medium: approximately 500 MB. -
Large: approximately 1 GB or more, only if the available machine can
safely run it.

For every run, record: - Dataset dimensions and file size. - Hardware
and software environment. - Wall-clock elapsed time. - Peak resident
memory. - Whether the run completed, failed, or exhausted resources. -
Any repeated reads, temporary disk usage, or unexpected behavior.

Tasks: - \[ \] Create deterministic benchmark fixtures or scripts. - \[
\] Ensure the same input data and environment are used for comparable
runs. - \[ \] Run capture, reread, group-by, join, and end-to-end
benchmarks. - \[ \] Save raw results in a versioned, reproducible
format. - \[ \] Identify the largest tested workload that completes
within acceptable resource limits. - \[ \] Document practical
dataset-size and concurrency guidance based on results. - \[ \] Only
after profiling, decide whether `DatasetStore` construction or
metadata-read caching is worthwhile. - \[ \] If caching is introduced,
test snapshot integrity and cross-process correctness.

**Acceptance criteria:** - Another developer can reproduce the
benchmark. - Results include time and peak memory, not just a subjective
performance assessment. - Usage guidance is explicitly tied to tested
workloads. - Any optimization is justified by measured results and
covered by tests.

### Phase 2 --- Decide the API security and deployment model

**Purpose:** Define what "safe to deploy" means before adding controls.

**Decision for the current scope:** Single-user, local-only use. The documented API
binds to `127.0.0.1`; no authentication, authorization, or per-user ownership is
provided. Do not expose it to a LAN or public network. The decision and storage, backup,
retention, upload, and concurrency boundaries are documented in
[`local-deployment-security.md`](design/local-deployment-security.md). A shared or remote
deployment requires a new decision and corresponding controls.

The status report does not establish whether the API is intended for
local use, a trusted internal network, or multiple independent users.
Make this decision first.

Tasks: - \[ \] Choose and document the intended deployment mode:
local-only, trusted internal, or multi-user/public. - \[ \] Identify the
data sensitivity and who may upload, inspect, compare, retrieve, or
delete datasets and reports. - \[ \] Decide whether users need
individual identities and per-user dataset ownership. - \[ \] Define
authentication and authorization requirements for the chosen mode. - \[
\] Define the storage isolation model and how ownership is enforced. -
\[ \] Define retention periods and deletion behavior for datasets,
snapshots, and reports. - \[ \] Define maximum upload size, request
concurrency, and storage-capacity behavior. - \[ \] Define expected CORS
origins and secret/configuration handling.

**Decision gate:** - If TraceIQ is strictly local-only, document that
boundary and the controls that prevent unintended network exposure. - If
TraceIQ serves multiple users or is reachable beyond a trusted local
environment, authentication, authorization, and per-user ownership are
release blockers.

**Acceptance criteria:** - A short architecture/security decision record
explains the deployment mode and its consequences. - Every endpoint has
an explicit access policy. - Retention, capacity, and concurrency
behavior are specified rather than left implicit.

### Phase 3 --- Implement API and operational hardening

Implement only the controls required by the approved deployment model.

**Status for local-only use:** The API has a health check, a default 100 MiB per-file
upload limit, predictable upload/storage errors, and dataset responses omit local paths.
Snapshots are retained until deleted; reports remain in SQLite. Backup/restore guidance
is documented. There is no aggregate disk quota. Core investigations are serialized to
one active analysis per API process; keep Uvicorn at its default single worker and avoid
parallel large uploads. Add ownership, authentication, quotas, retention automation,
and cross-process concurrency controls only if the target expands beyond local use.

Tasks: - \[ \] Add authentication if required by the deployment
decision. - \[ \] Enforce authorization on dataset and report
operations. - \[ \] Enforce per-user ownership wherever multiple users
are supported. - \[ \] Add tests for unauthorized access, cross-user
access, and permitted access. - \[ \] Define and implement
retention/cleanup behavior for persisted snapshots and reports. - \[ \]
Add request/concurrency controls appropriate to expected workload. - \[
\] Confirm upload-size limits are consistently enforced and error
responses are predictable. - \[ \] Add or verify health checks. - \[ \]
Document persistent-volume requirements and database backup/restore
procedures. - \[ \] Document secret management and CORS configuration. -
\[ \] Verify that server-local paths remain absent from public dataset
responses.

**Acceptance criteria:** - Security tests cover both allowed and denied
access paths. - Resource limits fail predictably and do not leave
corrupt or partial persisted state. - Cleanup behavior is tested and
documented. - Operational recovery steps are documented and have been
exercised where practical.

### Phase 4 --- Documentation alignment

**Purpose:** Make the documentation describe the product that actually
exists.

**Status:** Root, CLI, API, web, dataset lifecycle, implementation status, and next-steps
documentation now describe shipped behavior, configuration, local-use limits, and the
current verification evidence. The CLI/API test install includes Starlette's current
`httpx2` TestClient dependency.

Tasks: - \[ \] Update the root README to cover core, CLI, API, web app,
and dataset workflows. - \[ \] Keep the CLI README focused on CLI
installation, Windows CMD examples, commands, persistence behavior, and
exit codes. - \[ \] Document `TRACEIQ_DATA_DIR`, `TRACEIQ_REPORT_DB`,
and `TRACEIQ_MAX_UPLOAD_BYTES`, including defaults, accepted values, and
which component reads each variable. - \[ \] Document fresh-environment
installation and startup for each independently installable package. -
\[ \] Document the intended local/internal/production deployment mode. -
\[ \] Add benchmark methodology and tested workload guidance. - \[ \]
Update the implementation status report with completed work and
remaining risks. - \[ \] Remove or qualify the "95%" estimate unless it
is backed by a defined work breakdown and completion criteria.

**Acceptance criteria:** - Documentation commands and configuration
names match the code. - A developer unfamiliar with the repository can
follow the setup guide from a clean checkout. - The CLI's documented
exit codes and persistence defaults match actual behavior.

### Phase 5 --- Clean-checkout release verification

**Purpose:** Verify the product as a user or deployer would receive it.

**Status:** A fresh clone at `b1bb07b`, with the final API code and test-extra changes
applied, installed the core, CLI, and API packages in a new Python 3.13.9 environment.
The Python suite passed (**174 tests**), Ruff passed, and
`traceiq --help` worked. A clean web `npm ci` reported zero vulnerabilities; all 15 web
tests and the production build passed. API integration tests cover store, inspect,
compare, delete, and report persistence. A release tag has not been created.

Tasks: - \[ \] Start from a clean checkout at the intended release
commit. - \[ \] Install `traceiq-core` independently. - \[ \] Install
`traceiq-cli` independently and verify the `traceiq` console command. -
\[ \] Install and start the API using documented configuration. - \[ \]
Install dependencies and build the web app. - \[ \] Run the full Python
test suite. - \[ \] Run Ruff. - \[ \] Run web tests and the production
build. - \[ \] Run `git diff --check`. - \[ \] Exercise a complete
workflow: upload/store a dataset, inspect it, compare two datasets,
retrieve a report, and delete a stored dataset. - \[ \] Exercise CLI
workflows: inspect, keyed compare, keyless compare, JSON output,
persistence, and report retrieval. - \[ \] Verify documented exit codes
for success, operational failure, usage error, and partial
investigation. - \[ \] Verify behavior with a fresh database and with an
existing database. - \[ \] Record exact commands, environment, commit
hash, and results. - \[ \] Resolve release-blocking failures; record
non-blocking known issues. - \[ \] Tag a release candidate only after
the checklist passes.

**Acceptance criteria:** - All documented installation and usage paths
work from a clean checkout. - All automated tests/builds pass, with
warnings recorded and assessed. - End-to-end CLI, API, and web workflows
complete successfully. - The release candidate is traceable to a commit
and verification record.

## 4. Suggested issue breakdown

Create separate issues or milestones so work can be reviewed
independently:

1.  **Repository state and CLI milestone closure** (complete)
2.  **Core benchmark harness and representative datasets** (complete for the measured local tier)
3.  **Core performance results and usage limits** (initial tier measured; larger workloads and concurrency deferred)
4.  **Deployment-mode and security decision record** (local-only scope documented)
5.  **API authentication/authorization and ownership** (not required for local-only scope; required before shared access)
6.  **Retention, cleanup, concurrency, and capacity controls** (policies documented; no automatic retention or aggregate disk quota; one active investigation per process)
7.  **Deployment, backup/restore, and configuration documentation** (local use documented)
8.  **Root and package README alignment** (updated)
9.  **Clean-checkout release checklist** (verification passed; no release tag)
10. **Release candidate and final status update** (deferred until a release target is approved)

## 5. What not to do yet

-   Do not optimize `DatasetStore` caching before measuring the cost and
    verifying cross-process correctness.
-   Do not expose the API to multiple users or a public network while
    access control and ownership requirements remain unresolved.
-   Do not treat passing unit tests as proof of production readiness.
-   Do not claim a precise 95% completion level without a defined
    denominator, weighted work breakdown, and evidence for each item.
-   Do not combine unrelated changes into one large release commit;
    preserve the separate milestones described in the status report.

## 6. Definition of done

TraceIQ is ready for its intended release when:

-   Core, CLI, API, and web functionality are verified from a clean
    checkout.
-   Performance characteristics and practical workload limits are
    measured and documented.
-   The deployment model is explicit, and security controls match that
    model.
-   Persistence, retention, capacity, backup, and restore behavior are
    documented and tested to the required level.
-   Root and component documentation are accurate and consistent.
-   The release checklist passes and the release candidate is tied to a
    known commit.

## 7. Source-grounding and open questions

This plan is based on the implementation plan, current repository docs and
Git history, the recorded test/build results, and the reproducible benchmark
results. The progress percentage remains approximate because there is no
weighted work breakdown.

Decisions for the current local-use scope: the API is single-user and binds
to loopback; uploads are limited to 100 MiB per file by default; one core
investigation runs at a time per API process; snapshots remain until
deleted; reports have no automatic expiration. The CLI milestone is
committed and pushed.

Revisit these assumptions before expanding the release scope: expected
maximum file size and row count, supported hardware and operating systems,
concurrency beyond one active investigation per process, and any need for
shared or remote access. Remote access requires a new identity, ownership,
authentication, authorization, CORS, retention, and capacity decision.
