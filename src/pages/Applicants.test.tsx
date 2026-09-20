import { render, screen, fireEvent, waitFor } from "@testing-library/react";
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


// Test data that represents what the backend would return
const mockApplicants = [
  {
    id: 1,
    student_number: "1234567",
    first_name: "John",
    last_name: "Smith",
    source: "csc05",
    average: 78,
    application_status: "applied",
    decision_status: null,
  },
  {
    id: 2,
    student_number: "7654321",
    first_name: "Sarah",
    last_name: "Jones",
    source: "csc06",
    average: 85,
    application_status: "reviewed",
    decision_status: "Firm Offer",
  },
  {
    id: 3,
    student_number: "1111111",
    first_name: "Michael",
    last_name: "Brown",
    source: "csc05",
    average: 65,
    application_status: "decision_pending",
    decision_status: "Conditional Offer: Change application from CSC05 to CSC06",
  },
  {
    id: 4,
    student_number: "2222222",
    first_name: "Emily",
    last_name: "Davis",
    source: "csc06",
    average: null,
    application_status: "applied",
    decision_status: null,
  },
];


describe("Applicants page", () => {

  beforeEach(() => {
    vi.clearAllMocks();

    // First API call:
    // GET /programs/
    //
    // Second API call:
    // GET /applicants/list/{program_id}
    vi.mocked(apiFetch)
      .mockResolvedValueOnce([{ id: 1 }])
      .mockResolvedValueOnce(mockApplicants);
  });


  it("renders the Applicants page and loads applicants from the API", async () => {

    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    // Loading state should appear initially
    expect(
      screen.getByText("Loading applicants...")
    ).toBeInTheDocument();


    // Wait for applicant data to arrive
    expect(
      await screen.findByText("John")
    ).toBeInTheDocument();


    expect(
      screen.getByText("Smith")
    ).toBeInTheDocument();


    expect(
      screen.getByText("Sarah")
    ).toBeInTheDocument();


    // Check that the API was called correctly
    expect(apiFetch).toHaveBeenNthCalledWith(
      1,
      "/programs/"
    );


    expect(apiFetch).toHaveBeenNthCalledWith(
      2,
      "/applicants/list/1"
    );


    // Four applicants should be loaded
    expect(
      screen.getByText("4 of 4 applicants")
    ).toBeInTheDocument();
  });


  it("displays applicant information correctly", async () => {
  render(
    <MemoryRouter>
      <Applicants role="admin" />
    </MemoryRouter>
  );

  await screen.findByText("John");

  expect(screen.getByText("1234567")).toBeInTheDocument();
  expect(screen.getByText("78%")).toBeInTheDocument();

  const johnRow = screen.getByText("John").closest("tr");

  expect(johnRow).not.toBeNull();
  expect(johnRow).toHaveTextContent("SH001CSC05");
  expect(johnRow).toHaveTextContent("Applied");

});

  it("searches applicants by first name", async () => {

    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    await screen.findByText("John");


    const searchInput = screen.getByPlaceholderText(
      "Search for applicant by name or applicant ID"
    );


    fireEvent.change(searchInput, {
      target: {
        value: "Sarah",
      },
    });


    expect(
      screen.getByText("Sarah")
    ).toBeInTheDocument();


    expect(
      screen.queryByText("John")
    ).not.toBeInTheDocument();


    expect(
      screen.getByText("1 of 4 applicants")
    ).toBeInTheDocument();
  });


  it("searches applicants by surname", async () => {

    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    await screen.findByText("John");


    const searchInput = screen.getByPlaceholderText(
      "Search for applicant by name or applicant ID"
    );


    fireEvent.change(searchInput, {
      target: {
        value: "Brown",
      },
    });


    expect(
      screen.getByText("Michael")
    ).toBeInTheDocument();


    expect(
      screen.getByText("Brown")
    ).toBeInTheDocument();


    expect(
      screen.queryByText("John")
    ).not.toBeInTheDocument();
  });


  it("searches applicants by campus ID", async () => {

    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    await screen.findByText("John");


    const searchInput = screen.getByPlaceholderText(
      "Search for applicant by name or applicant ID"
    );


    fireEvent.change(searchInput, {
      target: {
        value: "7654321",
      },
    });


    expect(
      screen.getByText("Sarah")
    ).toBeInTheDocument();


    expect(
      screen.queryByText("John")
    ).not.toBeInTheDocument();
  });


  it("shows a message when no applicant matches the search", async () => {

    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    await screen.findByText("John");


    const searchInput = screen.getByPlaceholderText(
      "Search for applicant by name or applicant ID"
    );


    fireEvent.change(searchInput, {
      target: {
        value: "DoesNotExist",
      },
    });


    expect(
      screen.getByText(
        "No applicants match your search or filters."
      )
    ).toBeInTheDocument();
  });


  it("filters applicants by application status", async () => {

    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    await screen.findByText("John");


    fireEvent.click(
      screen.getByRole("button", {
        name: "Reviewed",
      })
    );


    expect(
      screen.getByText("Sarah")
    ).toBeInTheDocument();


    expect(
      screen.queryByText("John")
    ).not.toBeInTheDocument();


    expect(
      screen.getByText("1 of 4 applicants")
    ).toBeInTheDocument();
  });


  it("filters applicants by academic plan", async () => {

    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    await screen.findByText("John");


    const academicPlanSelect = screen.getByDisplayValue(
      "All academic plans"
    );


    fireEvent.change(academicPlanSelect, {
      target: {
        value: "SH001CSC06",
      },
    });


    expect(
      screen.getByText("Sarah")
    ).toBeInTheDocument();


    expect(
      screen.getByText("Emily")
    ).toBeInTheDocument();


    expect(
      screen.queryByText("John")
    ).not.toBeInTheDocument();


    expect(
      screen.getByText("2 of 4 applicants")
    ).toBeInTheDocument();
  });


  it("filters applicants by decision", async () => {

    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    await screen.findByText("John");


    const decisionSelect = screen.getByDisplayValue(
      "All decisions"
    );


    fireEvent.change(decisionSelect, {
      target: {
        value: "Conditional Offer",
      },
    });


    expect(
      screen.getByText("Michael")
    ).toBeInTheDocument();


    expect(
      screen.queryByText("Sarah")
    ).not.toBeInTheDocument();


    expect(
      screen.getByText("1 of 4 applicants")
    ).toBeInTheDocument();
  });


  it("clears all active filters", async () => {

  render(
    <MemoryRouter>
      <Applicants role="admin" />
    </MemoryRouter>
  );

  await screen.findByText("John");


  // Activate the Reviewed status filter
  fireEvent.click(
    screen.getByRole("button", {
      name: "Reviewed",
    })
  );


  // Only Sarah should remain
  expect(
    screen.getByText("Sarah")
  ).toBeInTheDocument();

  expect(
    screen.queryByText("John")
  ).not.toBeInTheDocument();


  // Clear the active filter
  fireEvent.click(
    screen.getByRole("button", {
      name: "Clear all filters",
    })
  );


  // All applicants should be visible again
  expect(
    screen.getByText("4 of 4 applicants")
  ).toBeInTheDocument();

  expect(
    screen.getByText("John")
  ).toBeInTheDocument();

  expect(
    screen.getByText("Sarah")
  ).toBeInTheDocument();
});

  it("sorts applicants by average", async () => {

    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    await screen.findByText("John");


    const rows = screen.getAllByRole("row");


    // Header row + applicant rows
    // Highest average should initially appear first.
    expect(rows[1]).toHaveTextContent("Sarah");
    expect(rows[2]).toHaveTextContent("John");


    fireEvent.click(
      screen.getByRole("button", {
        name: "Sort Average ↕",
      })
    );


    const sortedRows = screen.getAllByRole("row");


    // Lowest average should now appear first.
    expect(sortedRows[1]).toHaveTextContent("Michael");
    expect(sortedRows[2]).toHaveTextContent("John");
  });


  it("navigates to applicant details when an applicant is clicked", async () => {

    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    await screen.findByText("John");


    const applicantRow = screen
      .getByText("John")
      .closest("tr");


    expect(applicantRow).not.toBeNull();


    fireEvent.click(applicantRow!);


    expect(mockNavigate).toHaveBeenCalledWith(
      "/applicants/1234567"
    );
  });


  it("displays an API error when loading applicants fails", async () => {

    vi.mocked(apiFetch)
      .mockReset()
      .mockRejectedValue(
        new ApiError(
          500,
          "Internal server error"
        )
      );


    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    expect(
      await screen.findByText("Internal server error")
    ).toBeInTheDocument();


    expect(
      screen.queryByText("Loading...")
    ).not.toBeInTheDocument();
  });


  it("displays an error when no programme exists", async () => {

    vi.mocked(apiFetch)
      .mockReset()
      .mockResolvedValueOnce([]);


    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    expect(
      await screen.findByText(
        "No programme found. Create a programme before viewing applicants."
      )
    ).toBeInTheDocument();


    expect(apiFetch).toHaveBeenCalledTimes(1);


    expect(
      screen.queryByText("John")
    ).not.toBeInTheDocument();
  });


  it("clears the search using the X button", async () => {

    render(
      <MemoryRouter>
        <Applicants role="admin" />
      </MemoryRouter>
    );


    await screen.findByText("John");


    const searchInput = screen.getByPlaceholderText(
      "Search for applicant by name or applicant ID"
    );


    fireEvent.change(searchInput, {
      target: {
        value: "Sarah",
      },
    });


    expect(
      screen.getByText("1 of 4 applicants")
    ).toBeInTheDocument();


    fireEvent.click(
      screen.getByRole("button", {
        name: "x",
      })
    );


    expect(
      screen.getByText("4 of 4 applicants")
    ).toBeInTheDocument();


    expect(
      (searchInput as HTMLInputElement).value
    ).toBe("");
  });

});