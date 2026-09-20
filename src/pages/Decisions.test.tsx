import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";

import Decisions from "./Decisions";
import { setToken, setStoredRole, parseContentDispositionFilename } from "../api/client";

/**
 * The Decisions table shows the rows the ASR export writes, with ASR's own
 * column headers and decision wording (from the real "Decisions - 2022-11-07"
 * file). These tests stub the backend and check the page renders those rows
 * as-is, builds its Decision filter from the stored wording (no hardcoded
 * categories), and offers export to the roles allowed on this page.
 */

const EXPORT_ROWS = [
  {
    "Campus Id": "NKSMZW005", "Academic Plan": "SH001CSC05", "Last Name": "Nkosi",
    "First Name": "Mzwandile", "Decision": "Conditional Offer", "New": true,
  },
  {
    "Campus Id": "VNDEMM001", "Academic Plan": "SH001CSC05", "Last Name": "Van der Merwe",
    "First Name": "Emma", "Decision": "Conditional Offer: Change application from CSC05 to CSC06", "New": true,
  },
  {
    "Campus Id": "NLXGRE005", "Academic Plan": "SH001CSC06", "Last Name": "Nel",
    "First Name": "Gregory", "Decision": "Deny: Not competitive", "New": true,
  },
  {
    "Campus Id": "KHMTHA002", "Academic Plan": "SH001CSC06", "Last Name": "Khumalo",
    "First Name": "Thabo", "Decision": "Firm Offer", "New": true,
  },
];

// ADDED: mismatches and export are stubbed too; export calls are recorded
// so tests can check which filters were sent.
function stubBackend(rows: object[] = EXPORT_ROWS, mismatches: object[] = []) {
  const fetchMock = vi.fn(async (url: string, _init?: RequestInit) => {
    const body = url.endsWith("/programs/")
      ? [{ id: 1, name: "CS Honours", code: "CSC3003S" }]
      : url.includes("/decisions/export/1/preview")
      ? rows
      : url.includes("/decisions/mismatches/1")
      ? mismatches
      : url.includes("/decisions/export/1")
      ? { exported_count: 1, file_path: "x", message: "ok" }
      : null;
    return new Response(JSON.stringify(body), {
      status: body === null ? 404 : 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderAs(role: "admin" | "convener" | "committee_member") {
  return render(
    <MemoryRouter>
      <Decisions role={role} />
    </MemoryRouter>
  );
}

function table() {
  return screen.getByRole("table");
}

describe("Decisions page", () => {
  beforeEach(() => {
    localStorage.clear();
    setToken("jwt");
    setStoredRole("admin");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("uses the ASR export's column headers, in the export's order", async () => {
    stubBackend();
    renderAs("admin");
    await screen.findByText("NKSMZW005");

    const headers = within(table()).getAllByRole("columnheader").map((th) => th.textContent);
    expect(headers).toEqual(["Campus Id", "Academic Plan", "Last Name", "First Name", "Decision"]);
  });

  it("reads the export's own rows from the backend", async () => {
    const fetchMock = stubBackend();
    renderAs("admin");
    await screen.findByText("NKSMZW005");

    expect(
      fetchMock.mock.calls.some(([u]) => String(u).includes("/decisions/export/1/preview"))
    ).toBe(true);
    // Nothing from the old hardcoded mock array.
    expect(screen.queryByText("Ayanda Gumede")).not.toBeInTheDocument();
    expect(screen.queryByText("GMDAYA001")).not.toBeInTheDocument();
  });

  it("shows each cell exactly as the export writes it", async () => {
    stubBackend();
    renderAs("admin");
    await screen.findByText("VNDEMM001");

    const t = table();
    expect(within(t).getAllByText("SH001CSC05")).toHaveLength(2);
    expect(within(t).getAllByText("SH001CSC06")).toHaveLength(2);
    expect(within(t).getByText("Van der Merwe")).toBeInTheDocument();
    // A qualified decision is shown in full, not reduced to its category.
    expect(
      within(t).getByText("Conditional Offer: Change application from CSC05 to CSC06")
    ).toBeInTheDocument();
    expect(within(t).getByText("Firm Offer")).toBeInTheDocument();
    expect(within(t).getByText("Deny: Not competitive")).toBeInTheDocument();
  });

  it("builds the Decision filter from the stored wording, not a fixed list", async () => {
    stubBackend();
    renderAs("admin");
    await screen.findByText("NKSMZW005");

    const chips = screen
      .getAllByRole("button")
      .filter((el) => el.classList.contains("filter-option"))
      .map((el) => el.textContent);
    expect(chips).toEqual([
      "Conditional Offer",
      "Conditional Offer: Change application from CSC05 to CSC06",
      "Deny: Not competitive",
      "Firm Offer",
    ]);
    // Nothing that isn't in the DB, e.g. the old hardcoded option.
    expect(chips).not.toContain("Deny: Requirements not met");
  });

  it("filters on the exact stored Decision", async () => {
    stubBackend();
    renderAs("admin");
    await screen.findByText("NKSMZW005");

    const chip = screen.getAllByText("Conditional Offer").find((el) => el.tagName === "BUTTON")!;
    fireEvent.click(chip);

    await waitFor(() => {
      expect(screen.queryByText("NLXGRE005")).not.toBeInTheDocument();
    });
    expect(screen.queryByText("KHMTHA002")).not.toBeInTheDocument();
    expect(screen.queryByText("VNDEMM001")).not.toBeInTheDocument();
    expect(screen.getByText("NKSMZW005")).toBeInTheDocument();
  });

  it("filters by Academic Plan", async () => {
    stubBackend();
    renderAs("admin");
    await screen.findByText("NKSMZW005");

    fireEvent.change(screen.getByDisplayValue("All academic plans"), {
      target: { value: "SH001CSC06" },
    });

    await waitFor(() => {
      expect(screen.queryByText("NKSMZW005")).not.toBeInTheDocument();
    });
    expect(screen.getByText("NLXGRE005")).toBeInTheDocument();
    expect(screen.getByText("KHMTHA002")).toBeInTheDocument();
  });

  it("explains an empty page instead of showing a blank table", async () => {
    stubBackend([]);
    renderAs("admin");
    expect(await screen.findByText(/No decisions ready for export yet/)).toBeInTheDocument();
  });

  it("offers export to admin", async () => {
    stubBackend();
    renderAs("admin");
    expect(await screen.findByText("Generate Decision Export")).toBeInTheDocument();
  });

  it("does not offer export to conveners (canExport is admin-only)", async () => {
    stubBackend();
    renderAs("convener");
    await screen.findByText("NKSMZW005");
    expect(screen.queryByText("Generate Decision Export")).not.toBeInTheDocument();
  });

  it("does not offer export to committee members", async () => {
    stubBackend();
    renderAs("committee_member");
    await screen.findByText("NKSMZW005");
    expect(screen.queryByText("Generate Decision Export")).not.toBeInTheDocument();
  });
});

describe("Decisions page: new decisions, export per stage, faculty mismatches", () => {
  beforeEach(() => {
    localStorage.clear();
    setToken("jwt");
    setStoredRole("admin");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  const MIXED = [
    { ...EXPORT_ROWS[0], "New": true },
    { ...EXPORT_ROWS[3], "New": false },  // already sent to the faculty
  ];

  it("shows only new decisions by default, and all of them when unticked", async () => {
    stubBackend(MIXED);
    renderAs("admin");
    await screen.findByText("NKSMZW005");
    expect(screen.queryByText("KHMTHA002")).not.toBeInTheDocument();

    fireEvent.click(screen.getByLabelText(/Only new decisions/));

    expect(await screen.findByText("KHMTHA002")).toBeInTheDocument();
  });

  it("explains when nothing is new since the last export", async () => {
    stubBackend([{ ...EXPORT_ROWS[3], "New": false }]);
    renderAs("admin");
    expect(await screen.findByText(/No new decisions since the last export/)).toBeInTheDocument();
  });

  it("sends the page's filters with the export", async () => {
    const fetchMock = stubBackend();
    renderAs("admin");
    await screen.findByText("NKSMZW005");

    fireEvent.click(screen.getAllByText("Firm Offer").find((el) => el.tagName === "BUTTON")!);
    fireEvent.change(screen.getByDisplayValue("All academic plans"), { target: { value: "SH001CSC06" } });
    fireEvent.click(screen.getByText("Generate Decision Export"));

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([u, init]) => (init as RequestInit)?.method === "POST")).toBe(true);
    });
    const [url] = fetchMock.mock.calls.find(([, init]) => (init as RequestInit)?.method === "POST")!;
    const params = new URL(String(url), "http://x").searchParams;
    expect(params.get("only_new")).toBe("true");
    expect(params.getAll("decision")).toEqual(["Firm Offer"]);
    expect(params.get("academic_plan")).toBe("SH001CSC06");
  });

  it("lists disagreements with the faculty's records", async () => {
    stubBackend(EXPORT_ROWS, [{
      "Campus Id": "WDRAWN001", "Last Name": "Gone", "First Name": "Wendy",
      "Decision": "Firm Offer", "ASR Program Action": "WAPP", "ASR Program Status": "CN",
      "Issue": "Withdrawn or cancelled in faculty records",
    }]);
    renderAs("admin");

    fireEvent.click(await screen.findByText(/1 applicant disagrees/));

    expect(screen.getByText("WDRAWN001")).toBeInTheDocument();
    expect(screen.getByText("Withdrawn or cancelled in faculty records")).toBeInTheDocument();
    expect(screen.getByText("WAPP / CN")).toBeInTheDocument();
  });

  it("shows no mismatch panel when everything agrees", async () => {
    stubBackend();
    renderAs("admin");
    await screen.findByText("NKSMZW005");
    expect(screen.queryByText(/disagree with the faculty/)).not.toBeInTheDocument();
  });
});

describe("parseContentDispositionFilename", () => {
  it("decodes the RFC 5987 form the backend actually sends for ASR's filename", () => {
    // Captured from the real download endpoint.
    expect(
      parseContentDispositionFilename("attachment; filename*=utf-8''Decisions%20-%202026-09-19.xlsx")
    ).toBe("Decisions - 2026-09-19.xlsx");
  });

  it("keeps spaces in a quoted filename", () => {
    expect(
      parseContentDispositionFilename('attachment; filename="Decisions - 2026-09-19.xlsx"')
    ).toBe("Decisions - 2026-09-19.xlsx");
  });

  it("reads a bare filename", () => {
    expect(parseContentDispositionFilename("attachment; filename=report.xlsx")).toBe("report.xlsx");
  });

  it("returns null when there is no filename", () => {
    expect(parseContentDispositionFilename("attachment")).toBeNull();
  });
});
