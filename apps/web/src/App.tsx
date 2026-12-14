import { useState, type FormEvent } from "react";
import {
  addDataset,
  compareDatasets,
  compareStoredDatasets,
  deleteDataset,
  getReport,
  inspectDataset,
  inspectStoredDataset,
  listDatasets,
  type DatasetSnapshot,
  type InvestigationReport,
} from "./api";

type Workflow = "inspect" | "compare" | "report" | "datasets";

const workflows: Array<{ id: Workflow; label: string; number: string }> = [
  { id: "inspect", label: "Inspect", number: "01" },
  { id: "compare", label: "Compare", number: "02" },
  { id: "report", label: "Open report", number: "03" },
  { id: "datasets", label: "Datasets", number: "04" },
];

export default function App() {
  const [workflow, setWorkflow] = useState<Workflow>("inspect");
  const [file, setFile] = useState<File | null>(null);
  const [baseline, setBaseline] = useState<File | null>(null);
  const [candidate, setCandidate] = useState<File | null>(null);
  const [keyColumns, setKeyColumns] = useState("");
  const [reportId, setReportId] = useState("");
  const [persist, setPersist] = useState(false);
  const [report, setReport] = useState<InvestigationReport | null>(null);
  const [datasets, setDatasets] = useState<DatasetSnapshot[]>([]);
  const [datasetFile, setDatasetFile] = useState<File | null>(null);
  const [datasetId, setDatasetId] = useState("");
  const [datasetName, setDatasetName] = useState("");
  const [storedBaseline, setStoredBaseline] = useState("");
  const [storedCandidate, setStoredCandidate] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleInvestigation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setReport(null);
    setBusy(true);
    try {
      const result =
        workflow === "inspect"
          ? file
            ? await inspectDataset(file, persist)
            : null
          : baseline && candidate
            ? await compareDatasets(
                baseline,
                candidate,
                keyColumns
                  .split(",")
                  .map((column) => column.trim())
                  .filter(Boolean),
                persist,
              )
            : null;
      if (!result) {
        setError("Choose the required CSV file or files to continue.");
      } else {
        setReport(result);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The investigation could not be completed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleReportLookup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setReport(null);
    setBusy(true);
    try {
      setReport(await getReport(reportId.trim()));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The report could not be loaded.");
    } finally {
      setBusy(false);
    }
  }

  async function refreshDatasets() {
    setError(null);
    setBusy(true);
    try {
      setDatasets(await listDatasets());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The dataset library could not be loaded.");
    } finally {
      setBusy(false);
    }
  }

  async function handleStoreDataset(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!datasetFile) {
      setError("Choose a CSV file to store.");
      return;
    }
    setError(null);
    setBusy(true);
    try {
      const added = await addDataset(datasetFile, datasetId, datasetName);
      setDatasetFile(null);
      setDatasetId("");
      setDatasetName("");
      setDatasets((current) => [...current.filter((item) => item.dataset_id !== added.dataset_id), added]);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The dataset could not be stored.");
    } finally {
      setBusy(false);
    }
  }

  async function handleStoredInspect(id: string) {
    setError(null);
    setReport(null);
    setBusy(true);
    try {
      setReport(await inspectStoredDataset(id, persist));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The dataset could not be inspected.");
    } finally {
      setBusy(false);
    }
  }

  async function handleStoredCompare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!storedBaseline || !storedCandidate) {
      setError("Choose a baseline and candidate dataset.");
      return;
    }
    setError(null);
    setReport(null);
    setBusy(true);
    try {
      setReport(await compareStoredDatasets(
        storedBaseline,
        storedCandidate,
        keyColumns.split(",").map((column) => column.trim()).filter(Boolean),
        persist,
      ));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The datasets could not be compared.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteDataset(id: string) {
    setError(null);
    setBusy(true);
    try {
      await deleteDataset(id);
      setDatasets((current) => current.filter((item) => item.dataset_id !== id));
      if (storedBaseline === id) setStoredBaseline("");
      if (storedCandidate === id) setStoredCandidate("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The dataset could not be deleted.");
    } finally {
      setBusy(false);
    }
  }

  function selectWorkflow(nextWorkflow: Workflow) {
    setWorkflow(nextWorkflow);
    setError(null);
    setReport(null);
    if (nextWorkflow === "datasets") void refreshDatasets();
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="#top" aria-label="TraceIQ home">
          <span className="brand-mark" aria-hidden="true">
            <span />
            <span />
            <span />
          </span>
          <span>trace<span className="brand-accent">iq</span></span>
        </a>
        <div className="topbar-meta">
          <span className="api-indicator" aria-hidden="true" />
          <span>Investigation workspace</span>
          <span className="version-tag">LOCAL</span>
        </div>
      </header>

      <section className="intro" id="top">
        <div className="intro-copy">
          <p className="eyebrow"><span className="eyebrow-line" /> DATA FORENSICS, MADE CLEAR</p>
          <h1>Know what your data<br /><em>is telling you.</em></h1>
          <p className="intro-description">
            Profile a dataset or compare two snapshots. TraceIQ finds the changes,
            quality issues, and evidence worth your attention.
          </p>
        </div>
        <div className="intro-aside" aria-label="Investigation principles">
          <div className="orbit orbit-one" />
          <div className="orbit orbit-two" />
          <div className="orbit-core"><span>IQ</span></div>
          <div className="orbit-label orbit-label-top">PROFILE</div>
          <div className="orbit-label orbit-label-right">COMPARE</div>
          <div className="orbit-label orbit-label-bottom">EXPLAIN</div>
          <span className="orbit-dot dot-one" />
          <span className="orbit-dot dot-two" />
        </div>
      </section>

      <section className="workspace" aria-label="Start an investigation">
        <div className="workspace-heading">
          <div>
            <p className="eyebrow">START HERE</p>
            <h2>Choose an investigation</h2>
          </div>
          <span className="workspace-index">WORKSPACE / 01</span>
        </div>

        <nav className="workflow-tabs" aria-label="Investigation type">
          {workflows.map((item) => (
            <button
              aria-pressed={workflow === item.id}
              className={`workflow-tab ${workflow === item.id ? "is-active" : ""}`}
              key={item.id}
              onClick={() => selectWorkflow(item.id)}
              type="button"
            >
              <span className="tab-number">{item.number}</span>
              <span>{item.label}</span>
              <span className="tab-arrow" aria-hidden="true">↗</span>
            </button>
          ))}
        </nav>

        {workflow === "report" ? (
          <form className="investigation-form report-form" onSubmit={handleReportLookup}>
            <div className="form-copy">
              <span className="form-icon" aria-hidden="true">↳</span>
              <div>
                <h3>Return to a saved investigation</h3>
                <p>Enter the report ID to retrieve its findings and evidence.</p>
              </div>
            </div>
            <label className="field-label" htmlFor="report-id">Report ID</label>
            <div className="report-lookup-row">
              <input
                autoComplete="off"
                id="report-id"
                onChange={(event) => setReportId(event.target.value)}
                placeholder="e.g. r-01HZX…"
                required
                value={reportId}
              />
              <button className="primary-button" disabled={busy} type="submit">
                {busy ? "Loading report…" : "Retrieve report"}
                <span aria-hidden="true">↗</span>
              </button>
            </div>
          </form>
        ) : workflow === "datasets" ? (
          <div className="investigation-form dataset-workspace">
            <div className="form-copy">
              <span className="form-icon" aria-hidden="true">▤</span>
              <div>
                <h3>Manage reusable dataset snapshots</h3>
                <p>Store CSV snapshots once, then inspect or compare them whenever you need.</p>
              </div>
            </div>

            <form className="dataset-upload-form" onSubmit={handleStoreDataset}>
              <FileField file={datasetFile} id="dataset-file" label="Dataset CSV" onFileChange={setDatasetFile} />
              <div className="dataset-metadata-fields">
                <div>
                  <label className="field-label" htmlFor="dataset-id">Dataset ID (optional)</label>
                  <input id="dataset-id" onChange={(event) => setDatasetId(event.target.value)} placeholder="Generated if blank" value={datasetId} />
                </div>
                <div>
                  <label className="field-label" htmlFor="dataset-name">Dataset name (optional)</label>
                  <input id="dataset-name" onChange={(event) => setDatasetName(event.target.value)} placeholder={datasetFile?.name ?? "Defaults to filename"} value={datasetName} />
                </div>
                <button className="primary-button" disabled={busy || !datasetFile} type="submit">
                  {busy ? "Saving…" : "Store dataset"}<span aria-hidden="true">↗</span>
                </button>
              </div>
            </form>

            <div className="dataset-library-heading">
              <div><p className="eyebrow">SAVED SNAPSHOTS</p><h3>Dataset library <span className="count-badge">{datasets.length}</span></h3></div>
              <button className="secondary-button" disabled={busy} onClick={() => void refreshDatasets()} type="button">Refresh</button>
            </div>
            {datasets.length === 0 ? (
              <p className="dataset-empty">{busy ? "Loading datasets…" : "No saved datasets yet. Store a CSV above to get started."}</p>
            ) : (
              <div className="table-scroll dataset-table-wrap">
                <table className="dataset-table">
                  <thead><tr><th>Name</th><th>Dataset ID</th><th>Size</th><th>Added</th><th>Actions</th></tr></thead>
                  <tbody>{datasets.map((dataset) => (
                    <tr key={dataset.dataset_id}>
                      <th scope="row">{dataset.name}</th>
                      <td><code>{dataset.dataset_id}</code></td>
                      <td>{formatBytes(dataset.size_bytes)}</td>
                      <td>{new Date(dataset.created_at).toLocaleDateString()}</td>
                      <td className="dataset-actions">
                        <button aria-label={`Inspect ${dataset.name}`} className="text-button" disabled={busy} onClick={() => void handleStoredInspect(dataset.dataset_id)} type="button">Inspect</button>
                        <button aria-label={`Delete ${dataset.name}`} className="text-button danger-text" disabled={busy} onClick={() => void handleDeleteDataset(dataset.dataset_id)} type="button">Delete</button>
                      </td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            )}

            {datasets.length > 0 && (
              <form className="stored-compare" onSubmit={handleStoredCompare}>
                <div className="dataset-library-heading"><div><p className="eyebrow">COMPARE SNAPSHOTS</p><h3>Compare stored datasets</h3></div></div>
                <div className="stored-compare-grid">
                  <label className="key-field"><span className="field-label">Baseline dataset</span>
                    <select onChange={(event) => setStoredBaseline(event.target.value)} required value={storedBaseline}>
                      <option value="">Choose baseline</option>{datasets.map((item) => <option key={item.dataset_id} value={item.dataset_id}>{item.name} ({item.dataset_id})</option>)}
                    </select>
                  </label>
                  <label className="key-field"><span className="field-label">Candidate dataset</span>
                    <select onChange={(event) => setStoredCandidate(event.target.value)} required value={storedCandidate}>
                      <option value="">Choose candidate</option>{datasets.map((item) => <option key={item.dataset_id} value={item.dataset_id}>{item.name} ({item.dataset_id})</option>)}
                    </select>
                  </label>
                </div>
                <div className="key-field"><label className="field-label" htmlFor="stored-key-columns">Comparison key columns</label>
                  <input id="stored-key-columns" onChange={(event) => setKeyColumns(event.target.value)} placeholder="customer_id, order_id" value={keyColumns} />
                  <p className="field-hint">Separate composite key columns with commas. Leave empty for multiset comparison.</p>
                </div>
                <div className="form-footer">
                  <label className="persist-toggle" htmlFor="persist-stored-report"><input checked={persist} id="persist-stored-report" onChange={(event) => setPersist(event.target.checked)} type="checkbox" /><span className="custom-check" aria-hidden="true">✓</span><span>Save report for later</span></label>
                  <button className="primary-button" disabled={busy || datasets.length < 2} type="submit">{busy ? "Comparing…" : "Compare stored datasets"}<span aria-hidden="true">↗</span></button>
                </div>
              </form>
            )}
          </div>
        ) : (
          <form className="investigation-form" onSubmit={handleInvestigation}>
            <div className="form-copy">
              <span className="form-icon" aria-hidden="true">
                {workflow === "inspect" ? "◫" : "⇄"}
              </span>
              <div>
                <h3>{workflow === "inspect" ? "Profile one dataset" : "Compare two snapshots"}</h3>
                <p>
                  {workflow === "inspect"
                    ? "Get a clear baseline for structure, nulls, and duplicate rows."
                    : "Find added, removed, and modified records across versions."}
                </p>
              </div>
            </div>

            {workflow === "inspect" ? (
              <FileField
                file={file}
                id="inspect-file"
                label="CSV file"
                onFileChange={setFile}
              />
            ) : (
              <div className="file-grid">
                <FileField
                  file={baseline}
                  id="baseline-file"
                  label="Baseline CSV"
                  onFileChange={setBaseline}
                />
                <FileField
                  file={candidate}
                  id="candidate-file"
                  label="Candidate CSV"
                  onFileChange={setCandidate}
                />
              </div>
            )}

            {workflow === "compare" && (
              <div className="key-field">
                <label className="field-label" htmlFor="key-columns">Comparison key columns</label>
                <input
                  id="key-columns"
                  onChange={(event) => setKeyColumns(event.target.value)}
                  placeholder="customer_id, order_id"
                  value={keyColumns}
                />
                <p className="field-hint">Separate composite key columns with commas. Leave empty for multiset comparison.</p>
              </div>
            )}

            <div className="form-footer">
              <label className="persist-toggle" htmlFor="persist-report">
                <input
                  checked={persist}
                  id="persist-report"
                  onChange={(event) => setPersist(event.target.checked)}
                  type="checkbox"
                />
                <span className="custom-check" aria-hidden="true">✓</span>
                <span>Save report for later</span>
              </label>
              <span className="privacy-note">CSV snapshots are temporary</span>
              <button className="primary-button" disabled={busy} type="submit">
                {busy
                  ? "Analyzing…"
                  : workflow === "inspect"
                    ? "Run inspection"
                    : "Compare files"}
                <span aria-hidden="true">↗</span>
              </button>
            </div>
          </form>
        )}

        {error && <div className="error-message" role="alert"><span aria-hidden="true">!</span>{error}</div>}
      </section>

      {report && <ReportView report={report} />}
      <footer className="page-footer">
        <span>TRACEIQ <span className="footer-dot">·</span> DATA WITH CONTEXT</span>
        <span>Analysis powered by the TraceIQ core</span>
      </footer>
    </main>
  );
}

function FileField({
  file,
  id,
  label,
  onFileChange,
}: {
  file: File | null;
  id: string;
  label: string;
  onFileChange: (file: File | null) => void;
}) {
  return (
    <div className="file-field">
      <label className="field-label" htmlFor={id}>{label}</label>
      <label className={`dropzone ${file ? "has-file" : ""}`} htmlFor={id}>
        <input
          accept=".csv,text/csv"
          id={id}
          onChange={(event) => onFileChange(event.target.files?.[0] ?? null)}
          type="file"
        />
        <span className="upload-glyph" aria-hidden="true">↑</span>
        <span className="dropzone-copy">
          <strong>{file ? file.name : "Choose a CSV file"}</strong>
          <small>{file ? `${formatBytes(file.size)} · ready to analyze` : "Browse your files · CSV format"}</small>
        </span>
        <span className="browse-link">Browse</span>
      </label>
    </div>
  );
}

function ReportView({ report }: { report: InvestigationReport }) {
  const isPartial = report.analysis_status === "partial";
  const metrics = Object.entries(report.summary.totals);
  return (
    <section className="report-section" aria-label="Investigation report" aria-live="polite">
      <div className="report-topline">
        <p className="eyebrow"><span className="eyebrow-line" /> INVESTIGATION REPORT</p>
        <span className={`report-status ${isPartial ? "status-partial" : "status-complete"}`}>
          <span className="status-dot" />{isPartial ? "Partial report" : "Complete"}
        </span>
      </div>
      <div className="report-title-row">
        <div>
          <h2>{report.operation === "inspect" ? "Dataset profile" : "Comparison results"}</h2>
          <p className="report-id">REPORT <span>{report.report_id}</span></p>
        </div>
        <time dateTime={report.created_at}>{new Date(report.created_at).toLocaleString()}</time>
      </div>

      <div className="metric-grid">
        <MetricCard label="Findings" value={report.summary.finding_count} accent="teal" />
        {report.dataset_profiles.map((item) => (
          <MetricCard
            key={item.dataset_id}
            label={`${item.profile.row_count.toLocaleString()} rows · ${item.profile.column_count} columns`}
            value={item.profile.duplicate_row_count.toLocaleString()}
            suffix="duplicate rows"
            accent="ink"
          />
        ))}
        {metrics.map(([name, count]) => (
          <MetricCard key={name} label={humanize(name)} value={count.toLocaleString()} accent="ink" />
        ))}
      </div>

      <div className="report-columns">
        <div className="report-panel">
          <div className="panel-heading">
            <div><p className="eyebrow">01 / EXECUTION</p><h3>Investigation stages</h3></div>
          </div>
          <ol className="stage-list">
            {report.stages.map((stage, index) => (
              <li className={`stage-item stage-${stage.status}`} key={`${stage.stage}-${stage.dataset_id ?? index}-${index}`}>
                <span className="stage-marker">{stage.status === "completed" ? "✓" : stage.status === "failed" ? "!" : "–"}</span>
                <div className="stage-content">
                  <strong>{humanize(stage.stage)}</strong>
                  {stage.dataset_id && <span className="stage-dataset">{stage.dataset_id}</span>}
                  {stage.message && <p>{stage.message}</p>}
                </div>
                <span className="stage-status-label">{humanize(stage.status)}</span>
              </li>
            ))}
          </ol>
        </div>

        <div className="report-panel">
          <div className="panel-heading">
            <div><p className="eyebrow">02 / EVIDENCE</p><h3>Findings <span className="count-badge">{report.findings.length}</span></h3></div>
          </div>
          {report.findings.length === 0 ? (
            <div className="empty-findings"><span aria-hidden="true">✳</span><p>No findings to report.<br /><small>Your dataset passed the checks that ran.</small></p></div>
          ) : (
            <div className="finding-list">
              {report.findings.map((finding) => (
                <article className="finding-card" key={finding.finding_id}>
                  <div className="finding-heading">
                    <span className={`severity-pill severity-${finding.severity}`}>{humanize(finding.severity)}</span>
                    <span className="finding-kind">{humanize(finding.kind)}</span>
                  </div>
                  <p>{finding.message}</p>
                  {finding.affected_columns.length > 0 && (
                    <div className="finding-columns">{finding.affected_columns.map((column) => <span key={column}>{column}</span>)}</div>
                  )}
                  <dl className="finding-counts">
                    {Object.entries(finding.counts).map(([name, count]) => (
                      <div key={name}><dt>{humanize(name)}</dt><dd>{count.toLocaleString()}</dd></div>
                    ))}
                  </dl>
                  {(finding.evidence.method || Object.keys(finding.evidence.details).length > 0) && (
                    <div className="finding-evidence-context">
                      {finding.evidence.method && <p><strong>Evidence method</strong>{finding.evidence.method}</p>}
                      {Object.keys(finding.evidence.details).length > 0 && (
                        <details className="evidence-details">
                          <summary>Evidence details</summary>
                          <pre>{JSON.stringify(finding.evidence.details, null, 2)}</pre>
                        </details>
                      )}
                    </div>
                  )}
                  {finding.provenance && (
                    <p className="finding-provenance">
                      <strong>Provenance</strong>
                      <span>{humanize(finding.provenance.stage)} · {finding.provenance.method}</span>
                      {(finding.provenance.dataset_id || finding.provenance.baseline_dataset_id || finding.provenance.candidate_dataset_id) && (
                        <span className="provenance-datasets">
                          {[finding.provenance.dataset_id, finding.provenance.baseline_dataset_id, finding.provenance.candidate_dataset_id]
                            .filter((id): id is string => Boolean(id))
                            .join(" → ")}
                        </span>
                      )}
                    </p>
                  )}
                  {finding.evidence.examples.length > 0 && (
                    <details className="evidence-details">
                      <summary>View {finding.evidence.examples.length} evidence example{finding.evidence.examples.length === 1 ? "" : "s"}</summary>
                      <pre>{JSON.stringify(finding.evidence.examples, null, 2)}</pre>
                    </details>
                  )}
                </article>
              ))}
            </div>
          )}
        </div>
      </div>

      {report.dataset_profiles.length > 0 && (
        <div className="report-panel profile-panel">
          <div className="panel-heading">
            <div><p className="eyebrow">03 / STRUCTURE</p><h3>Column profiles</h3></div>
          </div>
          <div className="profile-tables">
            {report.dataset_profiles.map((item) => (
              <div className="profile-table-wrap" key={item.dataset_id}>
                <h4>{item.dataset_id}</h4>
                <div className="table-scroll">
                  <table>
                    <thead><tr><th>Column</th><th>Logical type</th><th>Null values</th><th>Null rate</th><th>Distinct</th></tr></thead>
                    <tbody>
                      {item.profile.columns.map((column) => (
                        <tr key={column.name}>
                          <th scope="row">{column.name}</th>
                          <td><span className="type-chip">{column.logical_type}</span></td>
                          <td>{column.null_count.toLocaleString()}</td>
                          <td>{column.null_percentage.toFixed(1)}%</td>
                          <td>{column.distinct_count?.toLocaleString() ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
      {report.warnings.map((warning, index) => (
        <p className="report-warning" key={`${warning}-${index}`}><span aria-hidden="true">!</span>{warning}</p>
      ))}
    </section>
  );
}

function MetricCard({
  label,
  value,
  suffix,
  accent,
}: {
  label: string;
  value: string | number;
  suffix?: string;
  accent: "ink" | "teal";
}) {
  return (
    <div className={`metric-card metric-${accent}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      {suffix && <small>{suffix}</small>}
    </div>
  );
}

function humanize(value: string) {
  return value.replace(/[._]/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
