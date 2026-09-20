/**
 * ApplicantDetails.test.tsx
 *
 * Tests for ApplicantDetails.tsx — the committee/convener review screen.
 * This page carries real decision logic on the frontend (classify(), the
 * vote-eligibility gate, the committee-results calculation) that mirrors
 * the backend's own rules, so a silent mismatch here would show a reviewer
 * an incorrect classification or a vote button that shouldn't be there —
 * exactly the kind of bug that's easy to miss by eye but easy to pin down
 * with a test.
 *
 * apiFetch is mocked throughout — no real backend is called. Each test
 * configures exactly the responses it needs via a small path-matching
 * mock (see mockApi below), matching the exact sequence of calls loadAll()
 * makes: /programs/, /applicants/list/{id}, /applicants/{id},
 * /marks/applicant/{id}, /criteria/{program}/{source} (optional),
 * /committee-votes/application/{id} and /decisions/application/{id}
 * (both optional, only when the applicant has an application_id).
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import ApplicantDetails from "../pages/ApplicantDetails";
import { ApiError } from "../api/client";

// ══════════════════════════════════════════════════════════════════
// Mocks
// ══════════════════════════════════════════════════════════════════

vi.mock("../api/client", async () => {
  const actual = await vi.importActual<any>("../api/client");
  return {
    ...actual,
    apiFetch: vi.fn(),
  };
});

vi.mock("../types", async () => {
  const actual = await vi.importActual<any>("../types");
  return {
    ...actual,
    canVote: vi.fn(),
  };
});

import { apiFetch } from "../api/client";
import { canVote } from "../types";

/**
 * Builds a mock apiFetch implementation from a plain object of
 * path -> response (or a function of the path, for dynamic cases).
 * Any path not listed rejects with a clear error, so a missing mock
 * shows up as an obvious test failure rather than a silent undefined.
 */
function mockApi(responses: Record<string, any>) {
  (apiFetch as any).mockImplementation((path: string) => {
    for (const key of Object.keys(responses)) {
      if (path === key || path.startsWith(key)) {
        const value = responses[key];
        if (value instanceof Error) return Promise.reject(value);
        return Promise.resolve(typeof value === "function" ? value(path) : value);
      }
    }
    return Promise.reject(new Error(`Unmocked apiFetch call: ${path}`));
  });
}

const BASE_PROGRAM = [{ id: 1 }];
const BASE_LIST_ROW = {
  id: 5,
  student_number: "SMTALI001",
  application_id: 10,
  application_status: "applied",
  average: null as number | null,
};
const BASE_APPLICANT = {
  id: 5,
  student_number: "SMTALI001",
  first_name: "Alice",
  last_name: "Smith",
  email: "alice@example.com",
  source: "csc05" as const,
  institution: null,
  motivation_text: null,
};

function renderPage(role: "admin" | "convener" | "committee" = "admin") {
  return render(
    <MemoryRouter initialEntries={["/applicants/SMTALI001"]}>
      <Routes>
        <Route path="/applicants/:campusID" element={<ApplicantDetails role={role} />} />
      </Routes>
    </MemoryRouter>
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  (canVote as any).mockReturnValue(false);
});

// ══════════════════════════════════════════════════════════════════
// Loading / error states
// ══════════════════════════════════════════════════════════════════

describe("loading and error states", () => {
  it("shows a loading message before data arrives", () => {
    (apiFetch as any).mockImplementation(() => new Promise(() => {})); // never resolves
    renderPage();
    expect(screen.getByText(/loading applicant/i)).toBeInTheDocument();
  });

  it("shows a clear error when no programme exists yet", async () => {
    mockApi({ "/programs/": [] });
    renderPage();
    await waitFor(() =>
      expect(screen.getByText(/no programme found/i)).toBeInTheDocument()
    );
  });

  it("shows a clear error when the campus ID matches no applicant", async () => {
    mockApi({
      "/programs/": BASE_PROGRAM,
      "/applicants/list/1": [], // no rows at all
    });
    renderPage();
    await waitFor(() =>
      expect(screen.getByText(/no applicant found with campus id/i)).toBeInTheDocument()
    );
  });

  it("shows a backend-down message when the network call itself fails", async () => {
    (apiFetch as any).mockImplementation(() => Promise.reject(new Error("network down")));
    renderPage();
    await waitFor(() =>
      expect(screen.getByText(/could not load applicant/i)).toBeInTheDocument()
    );
  });

  it("surfaces the real ApiError message when the backend returns one", async () => {
    (apiFetch as any).mockImplementation(() =>
      Promise.reject(new ApiError("Applicant not found", 404))
    );
    renderPage();
    await waitFor(() => expect(screen.getByText("Applicant not found")).toBeInTheDocument());
  });
});

// ══════════════════════════════════════════════════════════════════
// Successful load — basic rendering
// ══════════════════════════════════════════════════════════════════

describe("successful load", () => {
  function mockHappyPath(overrides: Partial<typeof BASE_LIST_ROW> = {}, applicantOverrides: Partial<typeof BASE_APPLICANT> = {}) {
    mockApi({
      "/programs/": BASE_PROGRAM,
      "/applicants/list/1": [{ ...BASE_LIST_ROW, ...overrides }],
      "/applicants/5": { ...BASE_APPLICANT, ...applicantOverrides },
      "/marks/applicant/5": [],
      "/criteria/1/csc05": new Error("no criteria yet"),
      "/committee-votes/application/10": { votes: [], current_user_has_voted: false },
      "/decisions/application/10": new Error("no decision yet"),
    });
  }

  it("renders the applicant's name and campus ID", async () => {
    mockHappyPath();
    renderPage();
    await waitFor(() => expect(screen.getByText("Alice Smith")).toBeInTheDocument());
    expect(screen.getAllByText(/SMTALI001/).length).toBeGreaterThan(0);
  });

  it("shows the institution field for a csc06 applicant but not for csc05", async () => {
    mockHappyPath({}, { source: "csc06", institution: "University of Ghana" });
    renderPage();
    await waitFor(() => expect(screen.getByText("University of Ghana")).toBeInTheDocument());
  });

  it("does not show an institution row for a csc05 applicant", async () => {
    mockHappyPath(); // source defaults to csc05
    renderPage();
    await waitFor(() => expect(screen.getByText("Alice Smith")).toBeInTheDocument());
    expect(screen.queryByText("Institution:")).not.toBeInTheDocument();
  });

  it('shows "No verified marks yet" when the applicant has no average', async () => {
    mockHappyPath({ average: null });
    renderPage();
    await waitFor(() => expect(screen.getAllByText(/no verified marks yet/i).length).toBeGreaterThan(0));
  });

  it("shows the average as a percentage when one exists", async () => {
    mockHappyPath({ average: 72.5 });
    renderPage();
    await waitFor(() => expect(screen.getAllByText("72.5%").length).toBeGreaterThan(0));
  });

  it('flags an unverified mark as "(not verified, not counted)"', async () => {
    mockApi({
      "/programs/": BASE_PROGRAM,
      "/applicants/list/1": [BASE_LIST_ROW],
      "/applicants/5": BASE_APPLICANT,
      "/marks/applicant/5": [
        { id: 1, course_id: "CSC2001F", course_name: null, mark: 65, status: "pending_verification" },
        { id: 2, course_id: "CSC2002S", course_name: null, mark: 70, status: "verified" },
      ],
      "/criteria/1/csc05": new Error("none"),
      "/committee-votes/application/10": { votes: [], current_user_has_voted: false },
      "/decisions/application/10": new Error("none"),
    });
    renderPage();
    await waitFor(() =>
      expect(screen.getByText(/CSC2001F.*not verified, not counted/)).toBeInTheDocument()
    );
    // The verified mark's label must NOT carry the same suffix.
    expect(screen.getByText("CSC2002S")).toBeInTheDocument();
  });
});

// ══════════════════════════════════════════════════════════════════
// classify() — mirrors ranking_service.classify_applicant exactly,
// so these pin the same boundary rules the backend tests already cover
// (test_ranking_service.py), just on the frontend copy of the logic.
// ══════════════════════════════════════════════════════════════════

describe("classification banner", () => {
  function mockWithAverageAndCriteria(average: number | null, criteria: any) {
    mockApi({
      "/programs/": BASE_PROGRAM,
      "/applicants/list/1": [{ ...BASE_LIST_ROW, average }],
      "/applicants/5": BASE_APPLICANT,
      "/marks/applicant/5": [],
      "/criteria/1/csc05": criteria === null ? new Error("none") : criteria,
      "/committee-votes/application/10": { votes: [], current_user_has_voted: false },
      "/decisions/application/10": new Error("none"),
    });
  }

  it('shows "no admission criteria set" when no criteria exists for the pathway', async () => {
    mockWithAverageAndCriteria(80, null);
    renderPage();
    await waitFor(() =>
      expect(screen.getByText(/no admission criteria set yet/i)).toBeInTheDocument()
    );
  });

  it('shows "cannot be classified" when there is no verified average', async () => {
    mockWithAverageAndCriteria(null, { threshold_accept: 70, threshold_reject: 55 });
    renderPage();
    await waitFor(() =>
      expect(screen.getByText(/no verified marks yet, so cannot be classified/i)).toBeInTheDocument()
    );
  });

  it("classifies an average at or above the accept threshold as accepted, automatically", async () => {
    mockWithAverageAndCriteria(70, { threshold_accept: 70, threshold_reject: 55 });
    renderPage();
    await waitFor(() => expect(screen.getByText("accepted")).toBeInTheDocument());
    expect(screen.getByText(/no committee review required/i)).toBeInTheDocument();
  });

  it("classifies an average at or below the reject threshold as rejected, automatically", async () => {
    mockWithAverageAndCriteria(55, { threshold_accept: 70, threshold_reject: 55 });
    renderPage();
    await waitFor(() => expect(screen.getByText("rejected")).toBeInTheDocument());
  });

  it("classifies an average strictly between the thresholds as borderline, needing committee review", async () => {
    mockWithAverageAndCriteria(60, { threshold_accept: 70, threshold_reject: 55 });
    renderPage();
    await waitFor(() =>
      expect(screen.getByText(/committee review required/i)).toBeInTheDocument()
    );
  });
});

// ══════════════════════════════════════════════════════════════════
// Committee voting — eligibility gate and results calculation
// ══════════════════════════════════════════════════════════════════

describe("committee voting", () => {
  const BORDERLINE_CRITERIA = { threshold_accept: 70, threshold_reject: 55 };

  function mockVotingScenario(opts: {
    average?: number;
    votes?: any[];
    currentUserHasVoted?: boolean;
    decision?: any | Error;
  }) {
    mockApi({
      "/programs/": BASE_PROGRAM,
      "/applicants/list/1": [{ ...BASE_LIST_ROW, average: opts.average ?? 60 }],
      "/applicants/5": BASE_APPLICANT,
      "/marks/applicant/5": [],
      "/criteria/1/csc05": BORDERLINE_CRITERIA,
      "/committee-votes/application/10": {
        votes: opts.votes ?? [],
        current_user_has_voted: opts.currentUserHasVoted ?? false,
      },
      "/decisions/application/10": opts.decision ?? new Error("none"),
    });
  }

  it("shows the vote input for a committee member on a borderline, still-open applicant", async () => {
    (canVote as any).mockReturnValue(true);
    mockVotingScenario({});
    renderPage("committee");
    await waitFor(() => expect(screen.getByText(/your vote/i)).toBeInTheDocument());
  });

  it("hides the vote input once the current user has already voted", async () => {
    (canVote as any).mockReturnValue(true);
    mockVotingScenario({ currentUserHasVoted: true });
    renderPage("committee");
    await waitFor(() =>
      expect(screen.getByText(/you have already voted/i)).toBeInTheDocument()
    );
    expect(screen.queryByText(/your vote/i)).not.toBeInTheDocument();
  });

  it("hides the vote input entirely for a role that cannot vote", async () => {
    (canVote as any).mockReturnValue(false);
    mockVotingScenario({});
    renderPage("admin");
    await waitFor(() => expect(screen.getByText(/committee review required/i)).toBeInTheDocument());
    expect(screen.queryByText(/your vote/i)).not.toBeInTheDocument();
  });

  it("hides the vote input once a final decision has closed voting", async () => {
    (canVote as any).mockReturnValue(true);
    mockVotingScenario({
      decision: { decision_status: "Firm Offer", decision_type: "automated", decision_date: "2026-01-01T00:00:00Z" },
    });
    renderPage("committee");
    await waitFor(() =>
      expect(screen.getByText(/final decision has already been recorded/i)).toBeInTheDocument()
    );
    expect(screen.queryByText(/your vote/i)).not.toBeInTheDocument();
  });

  it('shows "No votes cast yet" when nobody has voted', async () => {
    mockVotingScenario({});
    renderPage();
    await waitFor(() => expect(screen.getByText(/no votes cast yet/i)).toBeInTheDocument());
  });

  it("lists each cast vote with the voter's name and choice", async () => {
    mockVotingScenario({
      votes: [
        { voter_id: 1, voter_name: "Carol Convenor", vote: "accept" },
        { voter_id: 2, voter_name: "Dan Committee", vote: "reject" },
      ],
    });
    renderPage();
    await waitFor(() => expect(screen.getByText(/Carol Convenor/)).toBeInTheDocument());
    expect(screen.getByText("Accept")).toBeInTheDocument();
    expect(screen.getByText("Reject")).toBeInTheDocument();
  });

  it('shows the tally and "PENDING" result before the committee has decided', async () => {
    mockVotingScenario({
      votes: [{ voter_id: 1, voter_name: "A", vote: "accept" }],
    });
    renderPage();
    await waitFor(() => expect(screen.getByText(/1 \/ 1 → PENDING/)).toBeInTheDocument());
  });

  it('shows "ACCEPT" once a committee_vote decision is recorded and is not a deny', async () => {
    mockVotingScenario({
      votes: [
        { voter_id: 1, voter_name: "A", vote: "accept" },
        { voter_id: 2, voter_name: "B", vote: "accept" },
      ],
      decision: { decision_status: "Firm Offer", decision_type: "committee_vote", decision_date: "2026-01-01T00:00:00Z" },
    });
    renderPage();
    await waitFor(() => expect(screen.getByText(/2 \/ 2 → ACCEPT/)).toBeInTheDocument());
  });

  it('shows "REJECT" once a committee_vote decision starting with "Deny" is recorded', async () => {
    mockVotingScenario({
      votes: [{ voter_id: 1, voter_name: "A", vote: "reject" }],
      decision: { decision_status: "Deny: Not competitive", decision_type: "committee_vote", decision_date: "2026-01-01T00:00:00Z" },
    });
    renderPage();
    await waitFor(() => expect(screen.getByText(/0 \/ 1 → REJECT/)).toBeInTheDocument());
  });

  it("submits the selected vote to the correct endpoint", async () => {
    (canVote as any).mockReturnValue(true);
    mockVotingScenario({});
    renderPage("committee");
    await waitFor(() => expect(screen.getByText(/your vote/i)).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /submit vote/i }));

    await waitFor(() =>
      expect(apiFetch).toHaveBeenCalledWith(
        "/committee-votes/application/10?vote=accept",
        expect.objectContaining({ method: "POST" })
      )
    );
  });
});

// ══════════════════════════════════════════════════════════════════
// Convener decision card
// ══════════════════════════════════════════════════════════════════

describe("convener decision", () => {
  const BORDERLINE_CRITERIA = { threshold_accept: 70, threshold_reject: 55 };

  function mockConvenerScenario() {
    mockApi({
      "/programs/": BASE_PROGRAM,
      "/applicants/list/1": [{ ...BASE_LIST_ROW, average: 60 }],
      "/applicants/5": BASE_APPLICANT,
      "/marks/applicant/5": [],
      "/criteria/1/csc05": BORDERLINE_CRITERIA,
      "/committee-votes/application/10": { votes: [], current_user_has_voted: false },
      "/decisions/application/10": new Error("none"),
      "/decisions/": { id: 1 },
    });
  }

  it("only shows the convener decision card for a convener on a borderline applicant", async () => {
    mockConvenerScenario();
    renderPage("convener");
    await waitFor(() => expect(screen.getByText("Convener Decision")).toBeInTheDocument());
  });

  it("does not show the convener decision card for a non-convener role", async () => {
    mockConvenerScenario();
    renderPage("admin");
    await waitFor(() => expect(screen.getByText(/committee review required/i)).toBeInTheDocument());
    expect(screen.queryByText("Convener Decision")).not.toBeInTheDocument();
  });

  it("keeps the submit button disabled until a decision is selected", async () => {
    mockConvenerScenario();
    renderPage("convener");
    await waitFor(() => expect(screen.getByText("Convener Decision")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /submit decision/i })).toBeDisabled();
  });

  it("submits the exact decision text the convener selected, unmodified", async () => {
    mockConvenerScenario();
    renderPage("convener");
    await waitFor(() => expect(screen.getByText("Convener Decision")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText(/admission decision/i), {
      target: { value: "Conditional Offer" },
    });
    fireEvent.click(screen.getByRole("button", { name: /submit decision/i }));

    await waitFor(() =>
      expect(apiFetch).toHaveBeenCalledWith(
        "/decisions/",
        expect.objectContaining({
          method: "POST",
          body: expect.objectContaining({
            application_id: 10,
            decision_status: "Conditional Offer",
            decision_type: "convener_decision",
          }),
        })
      )
    );
  });
});

// ══════════════════════════════════════════════════════════════════
// Final decision display
// ══════════════════════════════════════════════════════════════════

describe("final decision display", () => {
  it('shows "Pending" when no decision has been recorded yet', async () => {
    mockApi({
      "/programs/": BASE_PROGRAM,
      "/applicants/list/1": [BASE_LIST_ROW],
      "/applicants/5": BASE_APPLICANT,
      "/marks/applicant/5": [],
      "/criteria/1/csc05": new Error("none"),
      "/committee-votes/application/10": { votes: [], current_user_has_voted: false },
      "/decisions/application/10": new Error("none"),
    });
    renderPage();
    await waitFor(() => expect(screen.getByText("Pending")).toBeInTheDocument());
  });

  it("shows the recorded decision status and date once one exists", async () => {
    mockApi({
      "/programs/": BASE_PROGRAM,
      "/applicants/list/1": [BASE_LIST_ROW],
      "/applicants/5": BASE_APPLICANT,
      "/marks/applicant/5": [],
      "/criteria/1/csc05": new Error("none"),
      "/committee-votes/application/10": { votes: [], current_user_has_voted: false },
      "/decisions/application/10": {
        decision_status: "Firm Offer",
        decision_type: "convener_decision",
        decision_date: "2026-01-01T00:00:00Z",
      },
    });
    renderPage();
    await waitFor(() => expect(screen.getByText("Firm Offer")).toBeInTheDocument());
    expect(screen.getByText(/Recorded/)).toBeInTheDocument();
  });
});
