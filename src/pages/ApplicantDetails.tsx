import { useEffect, useState } from "react";
import {useParams, useNavigate} from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { canVote, canDecide, canEnterMarks } from "../types";
import { apiFetch, ApiError } from "../api/client";

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import ApplicantDetails from "../pages/ApplicantDetails";
import { ApiError } from "../api/client";

// Reuses list endpoint Applicants.tsx already uses (average, application_id and status)
interface ApplicantListRow {
    id: number;
    student_number: string;
    application_id: number | null;
    application_status: string | null;
    // ADDED: the faculty's own record (latest ASR) and any disagreement with it
    asr_program_action?: string | null;
    asr_program_status?: string | null;
    asr_program_reason?: string | null;
    asr_mismatch?: string | null;
    average: number | null;
}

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
interface VotesResponse {
    votes: VoteEntry[];
    current_user_has_voted: boolean;
}

// GET /api/decisions/application/{application_id}
interface DecisionRow {
    decision_status: string;
    decision_type: string | null;
    decision_date: string;
}
interface Program {
    id: number;
}
interface ApplicantDetailsProps {
  role: Role;
}

// The convener's decision options on dropdown
const CONVENER_DECISIONS = [
    "Firm Offer",
    "Conditional Offer",
    "Conditional Offer: Change application from CSC05 to CSC06",
    "Deny: Not competitive",
    "Deny: requirements not met (duplicate application for CS)",
];

// Mirrors ranking_service.classify_applicant's own logic exactly so page doesnt disagree with what backend computes
function classify(
  average: number | null,
  criteria: CriteriaRow | null
): "accept" | "reject" | "borderline" | "no_criteria" | "no_verified_marks" {
  if (criteria === null) return "no_criteria";
  if (average === null) return "no_verified_marks";
  if (average >= criteria.threshold_accept) return "accept";
  if (average <= criteria.threshold_reject) return "reject";
  return "borderline";
}

function ApplicantDetails({ role }: ApplicantDetailsProps) {
    const userCanVote = canVote(role);

    //Retrieve campusID of applicant from URL to navigate into details
    const {campusID} = useParams();

    //Navigate back to applicant page
    const navigate = useNavigate();

    //Data from the backend
    const [applicant, setApplicant] = useState<ApplicantFull | null>(null);
    const [listRow, setListRow] = useState<ApplicantListRow | null>(null);
    const [marks, setMarks] = useState<MarkRow[]>([]);
    const [criteria, setCriteria] = useState<CriteriaRow | null>(null);
    const [votesData, setVotesData] = useState<VotesResponse | null>(null);

    //Final decision made
    const [decision, setDecision] = useState<DecisionRow | null>(null);

    //The convener's selected decision before it is submitted
    const [selectedConvenerDecision, setSelectedConvenerDecision] = useState("");

    //The current user's vote before it is submitted
    const [myVote, setMyVote] = useState<"accept" | "reject">("accept");

    const [loading, setLoading] = useState(true);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [actionError, setActionError] = useState<string | null>(null);
    const [saving, setSaving] = useState(false);
    // ADDED: set when criteria or votes couldn't be loaded (not "none exist")
    const [partialError, setPartialError] = useState<string | null>(null);

    // Loads everything the page shows. isCancelled lets a slower response for
    // a previous applicant be ignored when the user has already moved on.
    async function loadAll(isCancelled: () => boolean = () => false) {
        if (!campusID) return;
        setLoadError(null);
        setPartialError(null);
        try {
            const programs = await apiFetch<Program[]>("/programs/");
            if (isCancelled()) return;
            if (programs.length === 0) {
                setLoadError("No programme found.");
                return;
            }
            const programId = programs[0].id;

            const list = await apiFetch<ApplicantListRow[]>(`/applicants/list/${programId}`);
            if (isCancelled()) return;
            const row = list.find((r) => r.student_number === campusID);
            if (!row) {
                setLoadError(`No applicant found with Campus ID ${campusID}.`);
                return;
            }

            const full = await apiFetch<ApplicantFull>(`/applicants/${row.id}`);
            const applicantMarks = await apiFetch<MarkRow[]>(`/marks/applicant/${row.id}`);
            if (isCancelled()) return;
            setListRow(row);
            setApplicant(full);
            setMarks(applicantMarks);

            // Criteria may not exist yet for this pathway: a 404 is a normal
            // state. Any other failure is reported, not shown as "no criteria".
            try {
                const c = await apiFetch<CriteriaRow>(`/criteria/${programId}/${full.source}`);
                if (!isCancelled()) setCriteria(c);
            } catch (err) {
                if (isCancelled()) return;
                setCriteria(null);
                if (!(err instanceof ApiError && err.status === 404)) {
                    setPartialError("Could not load the admission criteria, so this applicant can't be classified right now.");
                }
            }

            if (row.application_id) {
                // A failure here shouldn't blank the whole page
                try {
                    const votes = await apiFetch<VotesResponse>(
                        `/committee-votes/application/${row.application_id}`
                    );
                    if (!isCancelled()) setVotesData(votes);
                } catch {
                    if (isCancelled()) return;
                    setVotesData(null);
                    setPartialError("Could not load the committee votes.");
                }

                // No decision recorded yet (404) is a normal state, not an error
                try {
                    const d = await apiFetch<DecisionRow>(`/decisions/application/${row.application_id}`);
                    if (!isCancelled()) setDecision(d);
                } catch {
                    if (!isCancelled()) setDecision(null);
                }
            }
        } catch (err) {
            if (isCancelled()) return;
            setLoadError(
                err instanceof ApiError ? err.message : "Could not load applicant. Is the backend running?"
            );
        } finally {
            if (!isCancelled()) setLoading(false);
        }
    }

    useEffect(() => {
        // Opening a different applicant starts from a clean page, not the
        // previous applicant's details.
        let cancelled = false;
        setLoading(true);
        setApplicant(null);
        setListRow(null);
        setMarks([]);
        setCriteria(null);
        setVotesData(null);
        setDecision(null);
        loadAll(() => cancelled);
        return () => {
            cancelled = true;
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [campusID]);

    //Save the convener's decision which is stored exactly as written, e.g. "Conditional Offer"
    async function handleConvenerDecision(newDecision: string) {
        if (!listRow?.application_id || newDecision === "") return;
        setSaving(true);
        setActionError(null);
        try {
            await apiFetch("/decisions/", {
                method: "POST",
                body: {
                    application_id: listRow.application_id,
                    decision_status: newDecision,
                    // criteria recalculation never overwrites this type
                    decision_type: "convener_decision",
                    condition_text: null,
                },
            });
            setSelectedConvenerDecision("");
            await loadAll();
        } catch (err) {
            setActionError(err instanceof ApiError ? err.message : "Could not record the decision.");
        } finally {
            setSaving(false);
        }
    }

    //Submit the current user's vote (one vote each, cannot be changed)
    async function handleVote() {
        if (!listRow?.application_id) return;
        setSaving(true);
        setActionError(null);
        try {
            await apiFetch(`/committee-votes/application/${listRow.application_id}?vote=${myVote}`, {
                method: "POST",
            });
            // The last vote may have produced the committee's decision
            await loadAll();
        } catch (err) {
            setActionError(err instanceof ApiError ? err.message : "Could not record your vote.");
        } finally {
            setSaving(false);
        }
    }

    if (loading || loadError || !applicant || !listRow) {
        return (
            <div className="app">
                <Sidebar role={role} active="applicants" />
                <main className="main">
                    <button className="back-button" onClick={() => navigate("/applicants")}>
                        Back to Applicants
                    </button>
                    {loading
                        ? <p>Loading applicant...</p>
                        : <p className="error-message">{loadError ?? "Applicant not found."}</p>}
                </main>
            </div>
        );
    }

    const votes = votesData?.votes ?? [];

    //Calculation for accept votes
    const acceptV = votes.filter(vote => vote.vote === "accept").length;

    const classification = classify(listRow.average, criteria);

    //Committee results which only final once the committee's decision is recorded
    let committeeResults = "Pending";
    if (decision?.decision_type === "committee_vote") {
        if (decision.decision_status.startsWith("Deny")) {
            committeeResults = "Reject";
        }
        else if (decision.decision_status !== "Under Review") {
            committeeResults = "Accept";
        }
    }

    /* Only a borderline classification needs committee review  and only while
     no final decision has been recorded. "Under Review" is not final.*/
    const votingIsClosed = decision !== null && decision.decision_status !== "Under Review";
    const showVoteInput =
        userCanVote &&
        !votesData?.current_user_has_voted &&
        !votingIsClosed &&
        classification === "borderline";

    const committeeHasDecided = decision?.decision_type === "committee_vote";

    const average = listRow.average !== null ? `${listRow.average}%` : "Not enough verified marks yet";

    return (
        <div className="app">
            {/* Sidebar */}
            <Sidebar role={role} active="applicants" />

            {/* Main section */}
            <main className="main">

                {/*Button to go to applicants page */}
                <button
                    className="back-button"
                    onClick={() => navigate("/applicants")}
                >
                     Back to Applicants
                </button>

                    {/*Applicant header section*/}
                    <div className="applicant-header">

                        <h1>Applicant Details</h1>

                        <h2>{applicant.first_name} {applicant.last_name}</h2>

                        <p className="applicant-id-large">
                            Campus Id: {applicant.student_number}
                        </p>

                    </div>

                    {partialError && <div className="error-message">{partialError}</div>}

                    {/*Personal information*/}
                    <div className="details-card">

                        <h2>Personal information</h2>

                        <div className="information-grid">
                            <span className="info-label">First Name:</span>
                            <span className="info-value">{applicant.first_name}</span>

                            <span className="info-label">Last Name:</span>
                            <span className="info-value">{applicant.last_name}</span>

                            <span className="info-label">Campus Id:</span>
                            <span className="info-value">{applicant.student_number ?? "—"}</span>

                            <span className="info-label">Email:</span>
                            <span className="info-value">{applicant.email ?? "—"}</span>

                            {applicant.source === "csc06" && (
                                <>
                                    <span className="info-label">Institution:</span>
                                    <span className="info-value">{applicant.institution ?? "Not yet recorded"}</span>
                                </>
                            )}
                        </div>
                    </div>

                     {/*Application */}
                    <div className="details-card">

                        <h2>Application</h2>

                        <div className="information-grid">

                            <span className="info-label">
                                    Academic plan:
                                </span>

                            <span className="info-value">
                                SH001{applicant.source.toUpperCase()}
                            </span>

                            <span className="info-label">
                                    Status:
                                </span>

                            <span className="info-value">
                                {listRow.application_status
                                    ? listRow.application_status.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase())
                                    : "—"}
                            </span>

                            <span className="info-label">
                                    Faculty record (ASR):
                                </span>

                            <span className="info-value">
                                {[listRow.asr_program_action, listRow.asr_program_status, listRow.asr_program_reason]
                                    .filter(Boolean)
                                    .join(" / ") || "—"}
                            </span>

                        </div>

                        {listRow.asr_mismatch && (
                            <p className="asr-warning">⚠ {listRow.asr_mismatch}</p>
                        )}
                    </div>
                    {/*Marks */}
                    <div className="details-card">

                            <h2>Academic results</h2>

                            {canEnterMarks(role) && (
                                <p>
                                    <button
                                        type="button"
                                        className="link-button"
                                        onClick={() => navigate(`/marks?q=${applicant.student_number}`)}
                                    >
                                        Enter or edit marks
                                    </button>
                                </p>
                            )}

                                <div className="information-grid">
                                {marks.map((m) => (
                                    <div key={m.id} style={{ display: "contents" }}>
                                        <span className="info-label">
                                            {m.course_id ?? m.course_name}
                                            {m.status !== "verified" && " (not verified, not counted)"}
                                        </span>

                                        <span className="info-value">
                                            {m.mark}%
                                        </span>
                                    </div>
                                ))}

                                <span className="info-value">
                                    Average
                                </span>

                                <span className="info-value">
                                    {average}
                                </span>


                        </div>
                    </div>

                    {/*Documents */}
                    <div className="details-card">

                        <h2>Documents</h2>

                        <div className="document-list">

                            <div className="document-item">
                                <span className="info-label">
                                        Motivation:
                                </span>

                                <p>{applicant.motivation_text ?? "No motivation submitted."}</p>
                            </div>

                        </div>
                    </div>

                    {/*Review */}
                    <div className="details-card ">
                        <h3>Applicant Review</h3>

                            <p className="review-description">Review the applicant's academic results</p>

                            <div className="review-average">
                                <span> Average </span>
                                <span>{average}</span>
                            </div>

                            {/* Why this applicant does or doesn't need committee review */}
                            {classification === "no_criteria" && (
                                <p>No admission criteria set yet for this pathway - nothing to classify against.</p>
                            )}
                            {classification === "no_verified_marks" && (
                                <p>This applicant doesn't have enough verified marks yet to be classified (UCT applicants need at least 3 of the 4 CS courses).</p>
                            )}
                            {(classification === "accept" || classification === "reject") && (
                                <p>
                                    Average of {listRow.average}% is {classification === "accept" ? "above" : "at or below"}{" "}
                                    the {classification} threshold - automatically{" "}
                                    <strong>{classification}ed</strong>. No committee review required.
                                </p>
                            )}
                            {classification === "borderline" && (
                                <p>
                                    Average of {listRow.average}% falls between the reject and accept thresholds -
                                    committee review required.
                                </p>
                            )}
                            {classification === "borderline" && votingIsClosed && (
                                <p>
                                    <strong>
                                        {decision?.decision_type === "convener_decision"
                                            ? "The convener has already decided this application - no further voting is needed."
                                            : "A final decision has already been recorded for this application."}
                                    </strong>
                                </p>
                            )}

                           <h3>Committee Votes</h3>

                            <div className="vote-grid">
                                {votes.length === 0 && <span>No votes cast yet.</span>}

                                {votes.map((vote, index) => (
                                    <div className="vote-member" key={vote.voter_id}>
                                        <label>Member {index + 1} ({vote.voter_name}): </label>
                                        <span>{vote.vote === "accept" ? "Accept" : "Reject"}</span>
                                    </div>
                                ))}

                                {userCanVote && votesData?.current_user_has_voted && (
                                    <p><em>You have already voted on this application.</em></p>
                                )}

                                {showVoteInput && (
                                    <div className="vote-member">
                                        <label htmlFor="my-vote">Your vote: </label>
                                        <select
                                            id="my-vote"
                                            value={myVote}
                                            onChange={(e) =>
                                                setMyVote(e.target.value as "accept" | "reject")
                                            }
                                        >
                                            <option value="accept">
                                                Accept
                                            </option>

                                            <option value="reject">
                                                Reject
                                            </option>
                                        </select>
                                        <button
                                            className="secondary-button"
                                            disabled={saving}
                                            onClick={handleVote}
                                        >
                                            Submit vote
                                        </button>
                                    </div>
                                )}
                            </div>
                    </div>

                    {/*Voting results */}
                    <div className="committee-results">

                        <span>Result:</span>

                        <span className={
                            committeeResults === "Accept"
                                    ? "result-accept"
                                    : committeeResults === "Reject"
                                    ? "result-reject"
                                    : ""
                            }
                        >
                            {acceptV} / {votes.length} → {committeeResults.toUpperCase()}
                        </span>
                    </div>

                    {/*Convener decision */}
                    {canDecide(role) && classification === "borderline" && (
                        <div className="details-card convener-decision-card">

                            <h2>Convener Decision</h2>

                            <p className="convener-description">
                                Select the final admission decision for this applicant.
                            </p>

                            {committeeHasDecided && (
                                <div className="committee-override-notice">
                                    The committee has already reached a decision.
                                    Selecting an option below will record this
                                    decision as the final decision.
                                </div>
                            )}

                            <div className="convener-decision-form">

                                <label
                                    htmlFor="convener-decision"
                                    className="decision-label"
                                >
                                    Admission Decision
                                </label>

                                <select
                                    id="convener-decision"
                                    className="decision-select"
                                    value={selectedConvenerDecision}
                                    onChange={(event) =>
                                        setSelectedConvenerDecision(event.target.value)
                                    }
                                    disabled={saving}
                                >
                                    <option value="">
                                        Select a decision
                                    </option>

                                    {CONVENER_DECISIONS.map((option) => (
                                        <option key={option} value={option}>
                                            {option}
                                        </option>
                                    ))}
                                </select>

                                {actionError && (
                                    <p className="error-message">
                                        {actionError}
                                    </p>
                                )}

                                <button
                                    className="convener-submit-button"
                                    disabled={saving || selectedConvenerDecision === ""}
                                    onClick={() => handleConvenerDecision(selectedConvenerDecision)}
                                >
                                    {saving
                                        ? "Recording Decision..."
                                        : committeeHasDecided
                                            ? "Record Convener Decision"
                                            : "Submit Decision"}
                                </button>

                            </div>
                        </div>
                    )}

                     {/*Final decision */}
                    <div className="details-card decision-card">
                        <h2>Admission Decision</h2>

                        <p>
                            Current decision:
                        </p>

                        <span className="decision-status">
                            {decision?.decision_status ?? "Pending"}
                        </span>

                        {decision && (
                            <p><em>Recorded {new Date(decision.decision_date).toLocaleString()}</em></p>
                        )}

                        {actionError && role !== "convener" && <p className="error-message">{actionError}</p>}
                    </div>

            </main>
        </div>

    )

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
      Promise.reject(new ApiError(404, "Applicant not found"))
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