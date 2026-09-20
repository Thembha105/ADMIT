import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import Applicants from "../pages/Applicants";
import { apiFetch, ApiError } from "../api/client";
import type { Role } from "../types";

vi.mock("../api/client", async () => {
  const actual = await vi.importActual<typeof import("../api/client")>(
    "../api/client"
  );
  return {
    ...actual,
    apiFetch: vi.fn(),
  };
});

const navigateMock = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>(
    "react-router-dom"
  );
  return {
    ...actual,
    useNavigate: () => navigateMock,
  };
});

const PROGRAMS = [{ id: 1 }];

// Three applicants covering: a numeric average, a lower numeric average,
// and no verified marks at all (average: null) — enough to exercise search,
// every filter, and the null-goes-last sort rule.
const NDLOVU = {
  id: 1,
  student_number: "MLKRAN020",
  first_name: "Ranjeet",
  last_name: "Ndlovu",
  source: "csc05",
  average: 78,
  application_status: "applied",
  decision_status: null,
};

const GUMEDE = {
  id: 2,
  student_number: "GMDAYA001",
  first_name: "Ayanda",
  last_name: "Gumede",
  source: "csc06",
  average: 65,
  application_status: "reviewed",
  decision_status: "Firm Offer",
};

const SMITH = {
  id: 3,
  student_number: "JANSMI201",
  first_name: "Jane",
  last_name: "Smith",
  source: "csc05",
  average: null,
  application_status: "decision_pending",
  decision_status: "Conditional Offer: Change application from CSC05 to CSC06",
};

const APPLICANTS = [NDLOVU, GUMEDE, SMITH];

function renderApplicants(role: Role = "admin") {
  render(
    <MemoryRouter>
      <Applicants role={role} />
    </MemoryRouter>
  );
}

// Row order helper — returns student numbers in the order they currently
// appear in the table body, skipping the header row.
function currentRowOrder(): string[] {
  const rows = screen.getAllByRole("row").slice(1); // drop <thead> row
  return rows.map(
    (row) => within(row).getByText((_, el) => el?.className === "applicant-id").textContent!
  );
}

describe("Applicants", () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset();
    navigateMock.mockReset();
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS) // GET /programs/
      .mockResolvedValueOnce(APPLICANTS); // GET /applicants/list/{id}
  });

  it("loads and renders every applicant, sorted by average descending with nulls last", async () => {
    renderApplicants();

    expect(await screen.findByText("3 of 3 applicants")).toBeInTheDocument();
    expect(currentRowOrder()).toEqual([
      "MLKRAN020", // 78
      "GMDAYA001", // 65
      "JANSMI201", // null -> last
    ]);
  });

  it("displays the academic plan, status, and decision columns correctly", async () => {
    renderApplicants();
    await screen.findByText("3 of 3 applicants");

    // academicPlanOf() -> "SH001" + source.toUpperCase(). Both Ndlovu and
    // Smith are csc05, so SH001CSC05 legitimately appears twice in the
    // table — scoped to <td> so the academic-plan filter <option> sharing
    // the same text isn't counted as a third match.
    expect(
      screen.getAllByText("SH001CSC05", { selector: "td" })
    ).toHaveLength(2); // Ndlovu, Smith
    expect(
      screen.getByText("SH001CSC06", { selector: "td" })
    ).toBeInTheDocument(); // Gumede

    // formatStatus() capitalizes and un-underscores application_status...
    expect(screen.getByText("Applied", { selector: "td" })).toBeInTheDocument();
    expect(screen.getByText("Decision pending", { selector: "td" })).toBeInTheDocument();

    // ...but decision_status is rendered raw, with no formatting at all.
    expect(screen.getByText("Firm Offer", { selector: "td" })).toBeInTheDocument();
    expect(
      screen.getByText(
        "Conditional Offer: Change application from CSC05 to CSC06"
      )
    ).toBeInTheDocument();
    // Ndlovu's decision_status is null -> renders as an em dash.
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(1);
  });

  it("shows the matching applicant when searching by first name", async () => {
    renderApplicants();
    await screen.findByText("3 of 3 applicants");

    const user = userEvent.setup();
    await user.type(
      screen.getByPlaceholderText(
        "Search for applicant by name or applicant ID"
      ),
      "Ranjeet"
    );

    expect(screen.getByText("1 of 3 applicants")).toBeInTheDocument();
    expect(screen.getByText("Ndlovu")).toBeInTheDocument();
    expect(screen.queryByText("Gumede")).not.toBeInTheDocument();
  });

  it("shows the matching applicant when searching by student number", async () => {
    renderApplicants();
    await screen.findByText("3 of 3 applicants");

    const user = userEvent.setup();
    await user.type(
      screen.getByPlaceholderText(
        "Search for applicant by name or applicant ID"
      ),
      "GMDAYA001"
    );

    expect(screen.getByText("1 of 3 applicants")).toBeInTheDocument();
    expect(screen.getByText("Gumede")).toBeInTheDocument();
  });

  it("shows a no-results message when nothing matches the search", async () => {
    renderApplicants();
    await screen.findByText("3 of 3 applicants");

    const user = userEvent.setup();
    await user.type(
      screen.getByPlaceholderText(
        "Search for applicant by name or applicant ID"
      ),
      "Nonexistent Name"
    );

    expect(
      await screen.findByText("No applicants match your search or filters.")
    ).toBeInTheDocument();
  });

  it("filters by application status", async () => {
    renderApplicants();
    await screen.findByText("3 of 3 applicants");

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Reviewed" }));

    expect(screen.getByText("1 of 3 applicants")).toBeInTheDocument();
    expect(screen.getByText("Gumede")).toBeInTheDocument();
    expect(screen.queryByText("Ndlovu")).not.toBeInTheDocument();
    expect(screen.queryByText("Smith")).not.toBeInTheDocument();
  });

  it("filters by academic plan", async () => {
    renderApplicants();
    await screen.findByText("3 of 3 applicants");

    const user = userEvent.setup();
    await user.selectOptions(
      screen.getByDisplayValue("All academic plans"),
      "SH001CSC06"
    );

    expect(screen.getByText("1 of 3 applicants")).toBeInTheDocument();
    expect(screen.getByText("Gumede")).toBeInTheDocument();
    expect(screen.queryByText("Ndlovu")).not.toBeInTheDocument();
    expect(screen.queryByText("Smith")).not.toBeInTheDocument();
  });

  it("filters by decision using a startsWith match against the raw decision text", async () => {
    renderApplicants();
    await screen.findByText("3 of 3 applicants");

    const user = userEvent.setup();
    await user.selectOptions(
      screen.getByDisplayValue("All decisions"),
      "Conditional Offer"
    );

    // Smith's decision_status is "Conditional Offer: Change application
    // from CSC05 to CSC06" — the filter must match on the PREFIX, not an
    // exact match, per the component's own comment.
    expect(screen.getByText("1 of 3 applicants")).toBeInTheDocument();
    expect(screen.getByText("Smith")).toBeInTheDocument();
    expect(screen.queryByText("Ndlovu")).not.toBeInTheDocument();
    expect(screen.queryByText("Gumede")).not.toBeInTheDocument();
  });

  it("clears every active filter and search term at once", async () => {
    renderApplicants();
    await screen.findByText("3 of 3 applicants");

    const user = userEvent.setup();
    await user.type(
      screen.getByPlaceholderText(
        "Search for applicant by name or applicant ID"
      ),
      "Ranjeet"
    );
    await user.click(screen.getByRole("button", { name: "Applied" }));
    await user.selectOptions(
      screen.getByDisplayValue("All academic plans"),
      "SH001CSC05"
    );

    expect(screen.getByText("1 of 3 applicants")).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Clear all filters" })
    );

    expect(screen.getByText("3 of 3 applicants")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Clear all filters" })
    ).not.toBeInTheDocument();
  });

  it("toggles sort direction, keeping the no-average applicant last either way", async () => {
    renderApplicants();
    await screen.findByText("3 of 3 applicants");

    // Default is descending: 78, 65, null.
    expect(currentRowOrder()).toEqual([
      "MLKRAN020",
      "GMDAYA001",
      "JANSMI201",
    ]);

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Sort Average/i }));

    // Ascending: 65, 78 — but the null-average applicant STAYS last, it
    // never moves to the front just because direction flipped.
    expect(currentRowOrder()).toEqual([
      "GMDAYA001",
      "MLKRAN020",
      "JANSMI201",
    ]);
  });

  it("navigates to the applicant's detail page when a row is clicked", async () => {
    renderApplicants();
    const row = await screen.findByText("Ndlovu");

    const user = userEvent.setup();
    await user.click(row.closest("tr")!);

    expect(navigateMock).toHaveBeenCalledWith("/applicants/MLKRAN020");
  });

  it("shows a message when no programme exists", async () => {
    vi.mocked(apiFetch).mockReset();
    vi.mocked(apiFetch).mockResolvedValueOnce([]); // GET /programs/ -> empty

    renderApplicants();

    expect(
      await screen.findByText(
        "No programme found. Create a programme before viewing applicants."
      )
    ).toBeInTheDocument();
  });

  it("shows a generic error message when the applicants fetch fails with a non-ApiError", async () => {
    vi.mocked(apiFetch).mockReset();
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockRejectedValueOnce(new Error("network down"));

    renderApplicants();

    expect(
      await screen.findByText(
        "Could not load applicants. Is the backend running?"
      )
    ).toBeInTheDocument();
  });

  it("shows the ApiError's own message when the applicants fetch fails with an ApiError", async () => {
    vi.mocked(apiFetch).mockReset();
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockRejectedValueOnce(new ApiError(500, "Internal server error"));

    renderApplicants();

    expect(
      await screen.findByText("Internal server error")
    ).toBeInTheDocument();
  });

  it("shows an em dash for the academic plan when source is null", async () => {
    vi.mocked(apiFetch).mockReset();
    vi.mocked(apiFetch).mockResolvedValueOnce(PROGRAMS).mockResolvedValueOnce([
      {
        id: 4,
        student_number: "NOSRC001",
        first_name: "No",
        last_name: "Source",
        source: null,
        average: 40,
        application_status: "applied",
        decision_status: null,
      },
    ]);

    renderApplicants();
    const row = await screen.findByText("Source");

    // Both the academic plan (source: null) and the decision (decision_status:
    // null) render as an em dash in this row, so two are expected here.
    expect(within(row.closest("tr")!).getAllByText("—")).toHaveLength(2);
  });
});
