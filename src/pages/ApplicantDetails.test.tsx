import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";
import { describe, it, expect, vi, beforeEach } from "vitest";

import ApplicantDetails from "./ApplicantDetails";
import { apiFetch, ApiError } from "../api/client";
import type { Role } from "../types";

// Keep the real ApiError class (the page checks it with instanceof) and
// replace only apiFetch, so no real backend is needed.
vi.mock("../api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/client")>()),
  apiFetch: vi.fn(),
}));


// ---- Test data, shaped like the backend's responses ----

const PROGRAMS = [{ id: 1 }];

// GET /applicants/list/1 — the page finds its applicant here by Campus Id
const LIST_ROW = {
  id: 10,
  student_number: "SMTJOH001",
  application_id: 100,
  application_status: "applied",
  asr_program_action: "DDEF",
  asr_program_status: "Applicant",
  asr_program_reason: null,
  asr_mismatch: null,
  average: 70, // between the thresholds below, so borderline
};

// GET /applicants/10
const FULL = {
  id: 10,
  student_number: "SMTJOH001",
  first_name: "John",
  last_name: "Smith",
  email: "john.smith@example.com",
  source: "csc05",
  institution: null,
  motivation_text: "I want to research machine learning.",
};

// GET /marks/applicant/10
const MARKS = [
  { id: 1, course_id: "CSC2001F", course_name: null, mark: 72, status: "verified" },
  { id: 2, course_id: "CSC2002S", course_name: null, mark: 68, status: "verified" },
  { id: 3, course_id: "CSC3002F", course_name: null, mark: 70, status: "verified" },
];

// GET /criteria/1/csc05
const CRITERIA = { threshold_accept: 75, threshold_reject: 60 };

// GET /committee-votes/application/100
const NO_VOTES = { votes: [], current_user_has_voted: false };


type Responses = Record<string, unknown>;

// Answers each apiFetch call by its path. A value that is an Error is
// thrown instead of returned; a path that isn't listed gets a 404, like the
// real backend for "not found" (no criteria yet, no decision yet).
function mockBackend(overrides: Responses = {}) {
  const responses: Responses = {
    "/programs/": PROGRAMS,
    "/applicants/list/1": [LIST_ROW],
    "/applicants/10": FULL,
    "/marks/applicant/10": MARKS,
    "/criteria/1/csc05": CRITERIA,
    "/committee-votes/application/100": NO_VOTES,
    ...overrides,
  };
  vi.mocked(apiFetch).mockImplementation(async (path: string, init?: { method?: string }) => {
    if (init?.method === "POST") return {};
    if (!(path in responses)) throw new ApiError(404, "Not found");
    const value = responses[path];
    if (value instanceof Error) throw value;
    return value;
  });
}

function LocationDisplay() {
  const location = useLocation();
  return <div data-testid="location">{location.pathname}</div>;
}

function renderDetails(role: Role = "admin", campusID = "SMTJOH001") {
  render(
    <MemoryRouter initialEntries={[`/applicants/${campusID}`]}>
      <Routes>
        <Route path="/applicants/:campusID" element={<ApplicantDetails role={role} />} />
        <Route path="/applicants" element={<LocationDisplay />} />
      </Routes>
    </MemoryRouter>
  );
}

// Waits until the applicant's details have loaded
async function loaded() {
  await screen.findByText("John Smith");
}


describe("ApplicantDetails", () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset();
    mockBackend();
  });

  it("loads the applicant and shows their full details", async () => {
    renderDetails();

    expect(screen.getByText("Loading applicant...")).toBeInTheDocument();
    await loaded();

    // Personal information
    expect(screen.getByText("Campus Id: SMTJOH001")).toBeInTheDocument();
    expect(screen.getByText("john.smith@example.com")).toBeInTheDocument();
    // Academic plan
    expect(screen.getByText("SH001CSC05")).toBeInTheDocument();
    // Marks and average
    expect(screen.getByText("CSC2001F")).toBeInTheDocument();
    expect(screen.getByText("72%")).toBeInTheDocument();
    expect(screen.getAllByText("70%").length).toBeGreaterThan(0);
    // Motivation
    expect(screen.getByText("I want to research machine learning.")).toBeInTheDocument();
  });

  it("calls every backend endpoint the page needs, with the right ids", async () => {
    renderDetails();
    await loaded();

    const paths = vi.mocked(apiFetch).mock.calls.map((call) => call[0]);
    expect(paths).toEqual([
      "/programs/",
      "/applicants/list/1",
      "/applicants/10",
      "/marks/applicant/10",
      "/criteria/1/csc05",
      "/committee-votes/application/100",
      "/decisions/application/100",
    ]);
  });

  it("goes back to the Applicants page when the back button is clicked", async () => {
    renderDetails();
    await loaded();

    fireEvent.click(screen.getByRole("button", { name: "Back to Applicants" }));

    expect(await screen.findByTestId("location")).toHaveTextContent("/applicants");
  });

  it("lets a committee member choose and submit a vote", async () => {
    renderDetails("committee_member");
    await loaded();

    fireEvent.change(screen.getByLabelText("Your vote:"), {
      target: { value: "reject" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit vote" }));

    await waitFor(() => {
      expect(apiFetch).toHaveBeenCalledWith(
        "/committee-votes/application/100?vote=reject",
        { method: "POST" }
      );
    });
  });

  it("hides the voting controls when the committee member has already voted", async () => {
    mockBackend({
      "/committee-votes/application/100": {
        votes: [{ voter_id: 3, voter_name: "Member One", vote: "accept" }],
        current_user_has_voted: true,
      },
    });

    renderDetails("committee_member");
    await loaded();

    expect(screen.getByText("You have already voted on this application.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Submit vote" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Your vote:")).not.toBeInTheDocument();
  });

  it("shows the decision form to the convener for a borderline applicant", async () => {
    renderDetails("convener");
    await loaded();

    expect(screen.getByRole("heading", { name: "Convener Decision" })).toBeInTheDocument();
    expect(screen.getByLabelText("Admission Decision")).toBeInTheDocument();
    // Nothing is chosen yet, so it can't be submitted
    expect(screen.getByRole("button", { name: "Submit Decision" })).toBeDisabled();
  });

  it("sends the convener's chosen decision to the backend", async () => {
    renderDetails("convener");
    await loaded();

    fireEvent.change(screen.getByLabelText("Admission Decision"), {
      target: { value: "Firm Offer" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit Decision" }));

    await waitFor(() => {
      expect(apiFetch).toHaveBeenCalledWith("/decisions/", {
        method: "POST",
        body: {
          application_id: 100,
          decision_status: "Firm Offer",
          decision_type: "convener_decision",
          condition_text: null,
        },
      });
    });
  });

  it("shows an error when no applicant has the requested Campus Id", async () => {
    renderDetails("admin", "NOBODY999");

    expect(
      await screen.findByText("No applicant found with Campus ID NOBODY999.")
    ).toBeInTheDocument();
    expect(screen.queryByText("Applicant Details")).not.toBeInTheDocument();
  });

  it("shows an error when a backend request fails", async () => {
    mockBackend({ "/programs/": new ApiError(500, "Internal server error") });

    renderDetails();

    expect(await screen.findByText("Internal server error")).toBeInTheDocument();
    // The user can still get back to the list
    expect(screen.getByRole("button", { name: "Back to Applicants" })).toBeInTheDocument();
  });

  it("handles a pathway with no admission criteria yet without an error", async () => {
    // No "/criteria/1/csc05" entry, so the mock answers 404, like the backend
    mockBackend({ "/criteria/1/csc05": new ApiError(404, "Not found") });

    renderDetails("convener");
    await loaded();

    expect(
      screen.getByText("No admission criteria set yet for this pathway - nothing to classify against.")
    ).toBeInTheDocument();
    // A missing pathway is normal, so no error banner is shown
    expect(screen.queryByText(/Could not load the admission criteria/)).not.toBeInTheDocument();
    // Nothing to decide on until criteria exist
    expect(screen.queryByRole("heading", { name: "Convener Decision" })).not.toBeInTheDocument();
  });
});
