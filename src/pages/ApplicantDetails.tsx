import { useEffect, useState } from "react";
import {useParams, useNavigate} from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { canVote, canDecide, canEnterMarks } from "../types";
import { apiFetch, ApiError } from "../api/client";

interface ApplicantFull {
    id: number;
    student_number: string;
    first_name: string;
    last_name: string;
    email: string | null;
    source: "csc05" | "csc06";
    institution: string | null;
    motivation_text: string | null;
}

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

// GET /api/marks/applicant/{id}
interface MarkRow {
    id: number;
    course_id: string | null;
    course_name: string | null;
    mark: number;
    status: "pending_verification" | "verified" | "rejected" | null;
}

// GET /api/criteria/{program_id}/{source}
interface CriteriaRow {
    threshold_accept: number;
    threshold_reject: number;
}

// GET /api/committee-votes/application/{application_id}
interface VoteEntry {
    voter_id: number;
    voter_name: string;
    vote: "accept" | "reject";
}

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

export default ApplicantDetails;
