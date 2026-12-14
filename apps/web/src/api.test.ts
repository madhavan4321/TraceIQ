import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  addDataset,
  compareDatasets,
  compareStoredDatasets,
  deleteDataset,
  getReport,
  inspectDataset,
  inspectStoredDataset,
  listDatasets,
  type InvestigationReport,
} from "./api";

const report: InvestigationReport = {
  report_id: "report-123",
  operation: "inspect",
  created_at: "2026-12-14T10:00:00Z",
  analysis_status: "complete",
  datasets: [],
  dataset_profiles: [],
  summary: { finding_count: 0, counts_by_severity: {}, totals: {} },
  findings: [],
  stages: [],
  warnings: [],
};

const dataset = {
  dataset_id: "orders-2026",
  name: "orders.csv",
  format: "csv",
  size_bytes: 42,
  content_sha256: "abc123",
  created_at: "2026-12-14T10:00:00Z",
};

function response(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  } as Response;
}

describe("TraceIQ API client", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn().mockResolvedValue(response(report));
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("uploads a file for inspection and returns the core report", async () => {
    const file = new File(["id,name\n1,Ada\n"], "customers.csv", { type: "text/csv" });

    await expect(inspectDataset(file, true)).resolves.toEqual(report);

    expect(fetchMock).toHaveBeenCalledOnce();
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/v1\/inspect$/);
    expect(init.method).toBe("POST");
    expect(init.headers).toBeUndefined();
    const body = init.body as FormData;
    expect(body.get("file")).toBe(file);
    expect(body.get("persist")).toBe("true");
  });

  it("sends each composite key as a repeated multipart field", async () => {
    const baseline = new File(["id\n1\n"], "before.csv", { type: "text/csv" });
    const candidate = new File(["id\n2\n"], "after.csv", { type: "text/csv" });

    await compareDatasets(baseline, candidate, ["account_id", "order_id"], false);

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/v1\/compare$/);
    expect(init.method).toBe("POST");
    const body = init.body as FormData;
    expect(body.get("baseline")).toBe(baseline);
    expect(body.get("candidate")).toBe(candidate);
    expect(body.getAll("key_columns")).toEqual(["account_id", "order_id"]);
    expect(body.get("persist")).toBe("false");
  });

  it("retrieves an exact report ID using a path-safe URL", async () => {
    await expect(getReport("report /2026")).resolves.toEqual(report);

    expect(fetchMock).toHaveBeenCalledWith(
      "/v1/reports/report%20%2F2026",
      undefined,
    );
  });

  it("surfaces API validation details on unsuccessful responses", async () => {
    fetchMock.mockResolvedValueOnce(response({ detail: "CSV structure is invalid" }, 422));

    await expect(
      inspectDataset(new File(["bad"], "bad.csv"), false),
    ).rejects.toThrow("CSV structure is invalid");
  });

  it("uses a status-based message when an error response has no detail", async () => {
    fetchMock.mockResolvedValueOnce(response({}, 500));

    await expect(getReport("missing")).rejects.toThrow("The API returned HTTP 500.");
  });

  it("handles non-JSON error bodies without masking the HTTP status", async () => {
    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 502,
      json: async () => {
        throw new SyntaxError("not JSON");
      },
    } as unknown as Response);

    await expect(getReport("unavailable")).rejects.toThrow("The API returned HTTP 502.");
  });

  it("stores a dataset with its optional ID and name", async () => {
    fetchMock.mockResolvedValueOnce(response(dataset, 201));
    const file = new File(["id\n1\n"], "orders.csv", { type: "text/csv" });

    await expect(addDataset(file, "orders-2026", "Orders snapshot")).resolves.toEqual(dataset);

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/v1\/datasets$/);
    expect(init.method).toBe("POST");
    const body = init.body as FormData;
    expect(body.get("file")).toBe(file);
    expect(body.get("dataset_id")).toBe("orders-2026");
    expect(body.get("name")).toBe("Orders snapshot");
  });

  it("lists and deletes datasets with path-safe IDs", async () => {
    fetchMock.mockResolvedValueOnce(response([dataset]));
    await expect(listDatasets()).resolves.toEqual([dataset]);
    fetchMock.mockResolvedValueOnce(response(null, 204));
    await expect(deleteDataset("orders /2026")).resolves.toBeUndefined();

    expect(fetchMock.mock.calls[0][0]).toBe("/v1/datasets");
    expect(fetchMock.mock.calls[1]).toEqual([
      "/v1/datasets/orders%20%2F2026",
      { method: "DELETE" },
    ]);
  });

  it("inspects and compares stored datasets using JSON requests", async () => {
    fetchMock.mockResolvedValueOnce(response(report));
    await expect(inspectStoredDataset("orders /2026", true)).resolves.toEqual(report);
    expect(fetchMock.mock.calls[0]).toEqual([
      "/v1/datasets/orders%20%2F2026/inspect",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ persist: true }),
      },
    ]);

    fetchMock.mockResolvedValueOnce(response(report));
    await expect(
      compareStoredDatasets("before", "after", ["account_id", "order_id"], false),
    ).resolves.toEqual(report);
    expect(fetchMock.mock.calls[1]).toEqual([
      "/v1/dataset-comparisons",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          baseline_dataset_id: "before",
          candidate_dataset_id: "after",
          key_columns: ["account_id", "order_id"],
          persist: false,
        }),
      },
    ]);
  });
});
