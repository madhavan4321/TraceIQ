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
