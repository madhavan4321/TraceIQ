export interface InvestigationReport {
  report_id: string;
  operation: "inspect" | "compare";
  created_at: string;
  analysis_status: "complete" | "partial";
  datasets: Array<{
    dataset_id: string;
    name: string;
    content_sha256?: string | null;
    content_hash_status?: string;
  }>;
  dataset_profiles: Array<{
    dataset_id: string;
    profile: {
      row_count: number;
      column_count: number;
      duplicate_row_count: number;
      columns: Array<{
        name: string;
        logical_type: string;
        null_count: number;
        null_percentage: number;
        distinct_count?: number | null;
      }>;
    };
  }>;
  summary: {
    finding_count: number;
    counts_by_severity: Record<string, number>;
    totals: Record<string, number>;
  };
  findings: Array<{
    finding_id: string;
    kind: string;
    severity: string;
    message: string;
    affected_columns: string[];
    counts: Record<string, number>;
    evidence: {
      method: string;
      counts: Record<string, number>;
      details: Record<string, unknown>;
      examples: Array<Record<string, unknown>>;
    };
    provenance?: {
      stage: string;
      method: string;
      dataset_id?: string | null;
      baseline_dataset_id?: string | null;
      candidate_dataset_id?: string | null;
    } | null;
  }>;
  stages: Array<{
    stage: string;
    status: "completed" | "failed" | "skipped";
    dataset_id?: string | null;
    error_code?: string | null;
    message?: string | null;
  }>;
  warnings: string[];
}

export interface DatasetSnapshot {
  dataset_id: string;
  name: string;
  format: string;
  size_bytes: number;
  content_sha256: string;
  created_at: string;
}

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ?? "";

async function requestReport(url: string, init?: RequestInit): Promise<InvestigationReport> {
  const response = await fetch(`${apiBaseUrl}${url}`, init);
  const payload: unknown = await response.json().catch(() => null);

  if (!response.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload
        ? String(payload.detail)
        : `The API returned HTTP ${response.status}.`;
    throw new Error(detail);
  }

  return payload as InvestigationReport;
}

export function inspectDataset(file: File, persist: boolean): Promise<InvestigationReport> {
  const body = new FormData();
  body.append("file", file);
  body.append("persist", String(persist));
  return requestReport("/v1/inspect", { method: "POST", body });
}

export function compareDatasets(
  baseline: File,
  candidate: File,
  keyColumns: string[],
  persist: boolean,
): Promise<InvestigationReport> {
  const body = new FormData();
  body.append("baseline", baseline);
  body.append("candidate", candidate);
  for (const keyColumn of keyColumns) {
    body.append("key_columns", keyColumn);
  }
  body.append("persist", String(persist));
  return requestReport("/v1/compare", { method: "POST", body });
}

export function getReport(reportId: string): Promise<InvestigationReport> {
  return requestReport(`/v1/reports/${encodeURIComponent(reportId)}`);
}

export async function listDatasets(): Promise<DatasetSnapshot[]> {
  const response = await fetch(`${apiBaseUrl}/v1/datasets`);
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = payload && typeof payload === "object" && "detail" in payload
      ? String(payload.detail)
      : `The API returned HTTP ${response.status}.`;
    throw new Error(detail);
  }
  return payload as DatasetSnapshot[];
}

export function addDataset(file: File, datasetId: string, name: string): Promise<DatasetSnapshot> {
  const body = new FormData();
  body.append("file", file);
  if (datasetId.trim()) body.append("dataset_id", datasetId.trim());
  if (name.trim()) body.append("name", name.trim());
  return requestJson("/v1/datasets", { method: "POST", body });
}

export async function deleteDataset(datasetId: string): Promise<void> {
  const response = await fetch(`${apiBaseUrl}/v1/datasets/${encodeURIComponent(datasetId)}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null);
    const detail = payload && typeof payload === "object" && "detail" in payload
      ? String(payload.detail)
      : `The API returned HTTP ${response.status}.`;
    throw new Error(detail);
  }
}

export function inspectStoredDataset(datasetId: string, persist: boolean): Promise<InvestigationReport> {
  return requestReport(`/v1/datasets/${encodeURIComponent(datasetId)}/inspect`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ persist }),
  });
}

export function compareStoredDatasets(
  baselineDatasetId: string,
  candidateDatasetId: string,
  keyColumns: string[],
  persist: boolean,
): Promise<InvestigationReport> {
  return requestReport("/v1/dataset-comparisons", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      baseline_dataset_id: baselineDatasetId,
      candidate_dataset_id: candidateDatasetId,
      key_columns: keyColumns,
      persist,
    }),
  });
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${url}`, init);
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = payload && typeof payload === "object" && "detail" in payload
      ? String(payload.detail)
      : `The API returned HTTP ${response.status}.`;
    throw new Error(detail);
  }
  return payload as T;
}
