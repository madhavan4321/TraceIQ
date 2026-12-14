import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { compareDatasets, getReport, inspectDataset } from "./api";
import type { InvestigationReport } from "./api";
import App from "./App";

vi.mock("./api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./api")>();
  return {
    ...actual,
    compareDatasets: vi.fn(),
    getReport: vi.fn(),
    inspectDataset: vi.fn(),
  };
});

const completeReport: InvestigationReport = {
  report_id: "report-123",
  operation: "inspect",
  created_at: "2026-12-14T12:00:00Z",
  analysis_status: "complete",
  datasets: [
    {
      dataset_id: "dataset-1",
      name: "customers.csv",
      content_sha256: "abc123",
      content_hash_status: "available",
    },
  ],
  dataset_profiles: [
    {
      dataset_id: "dataset-1",
      profile: {
        row_count: 2,
        column_count: 1,
        duplicate_row_count: 0,
        columns: [
          {
            name: "customer_id",
            logical_type: "integer",
            null_count: 0,
            null_percentage: 0,
            distinct_count: 2,
          },
        ],
      },
    },
  ],
  summary: { finding_count: 1, counts_by_severity: { warning: 1 }, totals: { row_count: 2 } },
  findings: [
    {
      finding_id: "finding-1",
      kind: "data.missing_values",
      severity: "warning",
      message: "A sample finding",
      affected_columns: ["customer_id"],
      counts: { missing_values: 1 },
      evidence: { method: "profile", counts: {}, details: {}, examples: [] },
    },
  ],
  stages: [{ stage: "profile", status: "completed", dataset_id: "dataset-1" }],
  warnings: [],
};

const mockedInspect = vi.mocked(inspectDataset);
const mockedCompare = vi.mocked(compareDatasets);
const mockedGetReport = vi.mocked(getReport);

describe("TraceIQ web workflows", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("uploads a CSV for inspection and renders the report", async () => {
    const user = userEvent.setup();
    mockedInspect.mockResolvedValue(completeReport);
    render(<App />);

    const file = new File(["customer_id\n1\n2\n"], "customers.csv", { type: "text/csv" });
    await user.upload(screen.getByLabelText("CSV file"), file);
    await user.click(screen.getByRole("button", { name: "Run inspection" }));

    expect(mockedInspect).toHaveBeenCalledWith(file, false);
    expect(await screen.findByText("Complete")).toBeInTheDocument();
    expect(screen.getByText("A sample finding")).toBeInTheDocument();
    expect(screen.getByText("report-123")).toBeInTheDocument();
  });

  it("compares uploads with composite keys and the persistence option", async () => {
    const user = userEvent.setup();
    const comparedReport = { ...completeReport, operation: "compare" as const };
    mockedCompare.mockResolvedValue(comparedReport);
    render(<App />);

    await user.click(screen.getByRole("button", { name: /Compare/ }));
    const baseline = new File(["account_id,order_id\nA,1\n"], "old.csv", {
      type: "text/csv",
    });
    const candidate = new File(["account_id,order_id\nA,2\n"], "new.csv", {
      type: "text/csv",
    });
    await user.upload(screen.getByLabelText("Baseline CSV"), baseline);
    await user.upload(screen.getByLabelText("Candidate CSV"), candidate);
    await user.type(screen.getByLabelText("Comparison key columns"), "account_id, order_id");
    await user.click(screen.getByRole("checkbox", { name: /Save report for later/ }));
    await user.click(screen.getByRole("button", { name: "Compare files" }));

    expect(mockedCompare).toHaveBeenCalledWith(
      baseline,
      candidate,
      ["account_id", "order_id"],
      true,
    );
    expect(await screen.findByText("Complete")).toBeInTheDocument();
  });

  it("retrieves a saved report by ID and shows partial status", async () => {
    const user = userEvent.setup();
    const partialReport: InvestigationReport = {
      ...completeReport,
      analysis_status: "partial",
      stages: [
        {
          stage: "records",
          status: "skipped",
          message: "A prior stage failed",
        },
      ],
    };
    mockedGetReport.mockResolvedValue(partialReport);
    render(<App />);

    await user.click(screen.getByRole("button", { name: /Open report/ }));
    await user.type(screen.getByLabelText("Report ID"), "report-123");
    await user.click(screen.getByRole("button", { name: "Retrieve report" }));

    expect(mockedGetReport).toHaveBeenCalledWith("report-123");
    expect(await screen.findByText("Partial report")).toBeInTheDocument();
    expect(screen.getByText("A prior stage failed")).toBeInTheDocument();
  });

  it("shows pending state and then a readable API error", async () => {
    const user = userEvent.setup();
    let rejectRequest: (error: Error) => void = () => undefined;
    mockedInspect.mockReturnValue(
      new Promise<InvestigationReport>((_resolve, reject) => {
        rejectRequest = reject;
      }),
    );
    render(<App />);

    const file = new File(["id\n1\n"], "data.csv", { type: "text/csv" });
    await user.upload(screen.getByLabelText("CSV file"), file);
    await user.click(screen.getByRole("button", { name: "Run inspection" }));

    expect(screen.getByText("Analyzing…")).toBeInTheDocument();
    rejectRequest(new Error("The upload exceeds the size limit."));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The upload exceeds the size limit.",
    );
  });
});
