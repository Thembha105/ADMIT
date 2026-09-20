import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, it, expect, vi, beforeEach } from "vitest";

import Applicants from "./Applicants";
import { apiFetch, ApiError } from "../api/client";


// Mock the API client
vi.mock("../api/client", () => {
  class ApiError extends Error {
    status: number;

    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  }

  return {
    apiFetch: vi.fn(),
    ApiError,
  };
});


// Mock navigation
const mockNavigate = vi.fn();

vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>(
    "react-router-dom"
  );

  return {
    ...actual,
    useNavigate: () => mockNavigate,
  };
});


// Test data shaped like GET /applicants/list/{program_id}. It covers each
// lifecycle Status, each kind of Decision, both academic plans, and one
// applicant with no average yet (no verified marks).
const mockApplicants = [
  {
    id: 1,
    student_number: "SMTJOH001",
    first_name: "John",
    last_name: "Smith",
    source: "csc05",
    average: 78,
    application_status: "applied",
    decision_status: null,
  },
  {
    id: 2,
    student_number: "JNSSAR002",
    first_name: "Sarah",
    last_name: "Jones",
    source: "csc06",
    average: 85,
    application_status: "ready_to_register",
    decision_status: "Firm Offer",
  },
  {
    id: 3,
    student_number: "BRWMIC003",
    first_name: "Michael",
    last_name: "Brown",
    source: "csc05",
    average: 65,
    application_status: "reviewed",
    decision_status: "Conditional Offer: Change application from CSC05 to CSC06",
  },
  {
    id: 4,
    student_number: "DVSEMI004",
    first_name: "Emily",
    last_name: "Davis",
    source: "csc06",
    average: null,
    application_status: "applied",
    decision_status: null,
  },
];


function renderApplicants() {
  render(
    <MemoryRouter>
      <Applicants role="admin" />
    </MemoryRouter>
  );
}

// Waits until the table has loaded
async function loaded() {
  await screen.findByText("John");
}

// The row that contains the given text
function rowOf(text: string) {
  const row = screen.getByText(text).closest("tr");
  expect(row).not.toBeNull();
  return row as HTMLTableRowElement;
}

function searchBox() {
  return screen.getByPlaceholderText(
    "Search for applicant by name or Campus Id"
  ) as HTMLInputElement;
}

function search(value: string) {
  fireEvent.change(searchBox(), { target: { value } });
}


describe("Applicants page", () => {

  beforeEach(() => {
    vi.clearAllMocks();

    // First API call:  GET /programs/
    // Second API call: GET /applicants/list/{program_id}
    vi.mocked(apiFetch)
      .mockResolvedValueOnce([{ id: 1 }])
      .mockResolvedValueOnce(mockApplicants);
  });


  it("loads the applicant list from the backend", async () => {
    renderApplicants();

    // Loading state appears first
    expect(screen.getByText("Loading applicants...")).toBeInTheDocument();

    await loaded();

    expect(screen.getByText("Sarah")).toBeInTheDocument();
    expect(screen.getByText("Michael")).toBeInTheDocument();
    expect(screen.getByText("Emily")).toBeInTheDocument();
    expect(screen.getByText("4 of 4 applicants")).toBeInTheDocument();
  });


  it("requests the programme details (GET /programs/)", async () => {
    renderApplicants();
    await loaded();

    expect(apiFetch).toHaveBeenNthCalledWith(1, "/programs/");
  });


  it("requests the applicants for that programme (GET /applicants/list/{programId})", async () => {
    vi.mocked(apiFetch)
      .mockReset()
      .mockResolvedValueOnce([{ id: 7 }])
      .mockResolvedValueOnce(mockApplicants);

    renderApplicants();
    await loaded();

    expect(apiFetch).toHaveBeenNthCalledWith(2, "/applicants/list/7");
    expect(apiFetch).toHaveBeenCalledTimes(2);
  });


  it("displays each applicant's name and surname", async () => {
    renderApplicants();
    await loaded();

    expect(rowOf("John")).toHaveTextContent("Smith");
    expect(rowOf("Sarah")).toHaveTextContent("Jones");
    expect(rowOf("Michael")).toHaveTextContent("Brown");
    expect(rowOf("Emily")).toHaveTextContent("Davis");
  });


  it("displays each applicant's Campus Id", async () => {
    renderApplicants();
    await loaded();

    expect(rowOf("John")).toHaveTextContent("SMTJOH001");
    expect(rowOf("Sarah")).toHaveTextContent("JNSSAR002");
    expect(rowOf("Michael")).toHaveTextContent("BRWMIC003");
    expect(rowOf("Emily")).toHaveTextContent("DVSEMI004");
  });


  it("displays each applicant's academic plan", async () => {
    renderApplicants();
    await loaded();

    expect(rowOf("John")).toHaveTextContent("SH001CSC05");
    expect(rowOf("Sarah")).toHaveTextContent("SH001CSC06");
  });


  it("displays each applicant's average, and a dash when there is none yet", async () => {
    renderApplicants();
    await loaded();

    expect(rowOf("John")).toHaveTextContent("78%");
    expect(rowOf("Sarah")).toHaveTextContent("85%");
    expect(rowOf("Emily")).toHaveTextContent("—");
    expect(rowOf("Emily")).not.toHaveTextContent("%");
  });


  it("displays each application's status", async () => {
    renderApplicants();
    await loaded();

    expect(rowOf("John")).toHaveTextContent("Applied");
    expect(rowOf("Michael")).toHaveTextContent("Reviewed");
    expect(rowOf("Sarah")).toHaveTextContent("Ready to register");
  });


  it("displays each application's decision exactly as stored", async () => {
    renderApplicants();
    await loaded();

    expect(rowOf("Sarah")).toHaveTextContent("Firm Offer");
    expect(rowOf("Michael")).toHaveTextContent(
      "Conditional Offer: Change application from CSC05 to CSC06"
    );
    // No decision yet
    expect(rowOf("John")).toHaveTextContent("—");
  });


  it("searches applicants by first name", async () => {
    renderApplicants();
    await loaded();

    search("Sarah");

    expect(screen.getByText("Sarah")).toBeInTheDocument();
    expect(screen.queryByText("John")).not.toBeInTheDocument();
    expect(screen.getByText("1 of 4 applicants")).toBeInTheDocument();
  });


  it("searches applicants by surname", async () => {
    renderApplicants();
    await loaded();

    search("Brown");

    expect(screen.getByText("Michael")).toBeInTheDocument();
    expect(screen.queryByText("John")).not.toBeInTheDocument();
    expect(screen.getByText("1 of 4 applicants")).toBeInTheDocument();
  });


  it("searches applicants by Campus Id", async () => {
    renderApplicants();
    await loaded();

    search("JNSSAR002");

    expect(screen.getByText("Sarah")).toBeInTheDocument();
    expect(screen.queryByText("John")).not.toBeInTheDocument();
    expect(screen.getByText("1 of 4 applicants")).toBeInTheDocument();
  });


  it("shows a message when no applicant matches the search", async () => {
    renderApplicants();
    await loaded();

    search("DoesNotExist");

    expect(
      screen.getByText("No applicants match your search or filters.")
    ).toBeInTheDocument();
    expect(screen.getByText("0 of 4 applicants")).toBeInTheDocument();
  });


  it("filters applicants by application status", async () => {
    renderApplicants();
    await loaded();

    fireEvent.click(screen.getByRole("button", { name: "Reviewed" }));

    expect(screen.getByText("Michael")).toBeInTheDocument();
    expect(screen.queryByText("John")).not.toBeInTheDocument();
    expect(screen.queryByText("Sarah")).not.toBeInTheDocument();
    expect(screen.getByText("1 of 4 applicants")).toBeInTheDocument();
  });


  it("filters applicants by academic plan", async () => {
    renderApplicants();
    await loaded();

    fireEvent.change(screen.getByLabelText("Academic plan"), {
      target: { value: "SH001CSC06" },
    });

    expect(screen.getByText("Sarah")).toBeInTheDocument();
    expect(screen.getByText("Emily")).toBeInTheDocument();
    expect(screen.queryByText("John")).not.toBeInTheDocument();
    expect(screen.getByText("2 of 4 applicants")).toBeInTheDocument();
  });


  it("filters applicants by decision", async () => {
    renderApplicants();
    await loaded();

    // "Conditional Offer" also matches the longer stored wording
    fireEvent.change(screen.getByLabelText("Decision"), {
      target: { value: "Conditional Offer" },
    });

    expect(screen.getByText("Michael")).toBeInTheDocument();
    expect(screen.queryByText("Sarah")).not.toBeInTheDocument();
    expect(screen.getByText("1 of 4 applicants")).toBeInTheDocument();
  });


  it("clears all active filters", async () => {
    renderApplicants();
    await loaded();

    fireEvent.click(screen.getByRole("button", { name: "Reviewed" }));
    fireEvent.change(screen.getByLabelText("Academic plan"), {
      target: { value: "SH001CSC05" },
    });
    expect(screen.getByText("1 of 4 applicants")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Clear all filters" }));

    expect(screen.getByText("4 of 4 applicants")).toBeInTheDocument();
    expect(screen.getByText("John")).toBeInTheDocument();
    expect(screen.getByText("Sarah")).toBeInTheDocument();
    expect(
      (screen.getByLabelText("Academic plan") as HTMLSelectElement).value
    ).toBe("All academic plans");
  });


  it("sorts applicants by average, keeping applicants without an average last", async () => {
    renderApplicants();
    await loaded();

    // Highest average first by default; no average goes last
    let rows = screen.getAllByRole("row");
    expect(rows[1]).toHaveTextContent("Sarah");
    expect(rows[2]).toHaveTextContent("John");
    expect(rows[3]).toHaveTextContent("Michael");
    expect(rows[4]).toHaveTextContent("Emily");

    fireEvent.click(screen.getByRole("button", { name: "Sort Average ↕" }));

    // Lowest average first; still no average last
    rows = screen.getAllByRole("row");
    expect(rows[1]).toHaveTextContent("Michael");
    expect(rows[2]).toHaveTextContent("John");
    expect(rows[3]).toHaveTextContent("Sarah");
    expect(rows[4]).toHaveTextContent("Emily");
  });


  it("navigates to the applicant's details page when an applicant is clicked", async () => {
    renderApplicants();
    await loaded();

    fireEvent.click(rowOf("John"));

    expect(mockNavigate).toHaveBeenCalledWith("/applicants/SMTJOH001");
  });


  it("displays an API error when loading applicants fails", async () => {
    vi.mocked(apiFetch)
      .mockReset()
      .mockRejectedValue(new ApiError(500, "Internal server error"));

    renderApplicants();

    expect(await screen.findByText("Internal server error")).toBeInTheDocument();
    expect(screen.queryByText("Loading applicants...")).not.toBeInTheDocument();
  });


  it("displays an error when no programme exists", async () => {
    vi.mocked(apiFetch)
      .mockReset()
      .mockResolvedValueOnce([]);

    renderApplicants();

    expect(
      await screen.findByText(
        "No programme found. Create a programme before viewing applicants."
      )
    ).toBeInTheDocument();

    // It never asks for applicants when there is no programme
    expect(apiFetch).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("John")).not.toBeInTheDocument();
  });


  it("clears the search using the X button", async () => {
    renderApplicants();
    await loaded();

    search("Sarah");
    expect(screen.getByText("1 of 4 applicants")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "x" }));

    expect(screen.getByText("4 of 4 applicants")).toBeInTheDocument();
    expect(searchBox().value).toBe("");
    // The X button disappears once the search is empty
    expect(screen.queryByRole("button", { name: "x" })).not.toBeInTheDocument();
  });
});
