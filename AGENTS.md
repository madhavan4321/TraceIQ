# TraceIQ contributor guidance

- Keep data analysis and report construction in the independently installable `traceiq-core` package.
- CLI and API layers must call the shared core and must not duplicate investigation logic.
- Keep analysis result models independent of terminal, HTTP, or web presentation formatting.
- Preserve deterministic comparison contracts: row order is ignored, logical types are normalized, and null or duplicate comparison keys are reported as invalid.
- Findings must include structured evidence, severity, affected columns, and relevant counts. Bound all examples using the configured report limit.
- Findings in assembled reports must include typed provenance: stage, method, and the relevant dataset IDs.
- Keyed record comparison requires keys to exist, be non-null and unique on both sides, with matching logical types. Never infer changes from invalid keys.
- Keyless comparison uses multiset counts and must return non-comparable when no shared comparable columns remain.
- Keyed modified-record detection compares shared non-key columns and excludes schema-changed columns; null equals null, while null/non-null differs.
- Keep CSV analysis lazy and bounded. A `LazyFrame` can rescan its source on each execution; stage each CSV once to temporary Parquet for multi-stage investigations, then document and benchmark downstream rereads and group/join memory use.
- Investigation reports must identify completed, failed, and skipped stages. Persist JSON reports atomically with explicit duplicate-ID behavior.
- Use type hints, clear domain errors, and tests for behavior introduced in each milestone.
- Do not implement ingestion, comparison algorithms, CLI, API, or frontend until the corresponding milestone is approved.

## Git and GitHub Workflow

Codex is responsible for managing Git operations throughout TraceIQ development.

For every completed milestone:

1. Inspect git status and identify all changed files.
2. Review the diff before staging.
3. Ensure no virtual environments, credentials, temporary files, databases or unrelated files are included.
4. Run the complete test suite and lint checks.
5. Stage only intended project files.
6. Show the staged diff summary.
7. Request user permission before creating a commit.
8. After approval, create a descriptive commit.
9. Verify the commit and working tree.
10. Request separate user permission before pushing to GitHub.
11. After approval, push to the configured remote.
12. Verify the remote branch and commit.

Rules:
- Never force-push.
- Never amend or rewrite existing commits without explicit approval.
- Never commit failing tests without explicit approval.
- Never push automatically.
- Never use broad staging commands without first reviewing their effects.
- Preserve unrelated user files and changes.
- Never expose credentials or tokens in logs or reports.

The user may authorize individual Git operations through Codex permission prompts.