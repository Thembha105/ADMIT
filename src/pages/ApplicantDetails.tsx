import { useEffect, useState } from "react";
import {useParams, useNavigate} from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { canVote, canDecide } from "../types";
import { apiFetch, ApiError } from "../api/client";


interface ApplicantDetailsProps {
    role: Role;
}

// GET /api/applicants/{id}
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

// One row of GET /api/applicants/list/{program_id} — carries the
// application id, status and verified-only average.
interface ApplicantListRow {
    id: number;
    student_number: string;
    application_id: number | null;
    application_status: string | null;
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
// decision_status is stored in ASR's own words, e.g. "Conditional Offer".
interface DecisionRow {
    decision_status: string;
    decision_type: string | null;
}

interface Program {
    id: number;
}

// Same rule as the backend's ranking_service.classify_applicant
function isBorderline(average: number | null, criteria: CriteriaRow | null): boolean {
    if (average === null || criteria === null) return false;
    return average > criteria.threshold_reject && average < criteria.threshold_accept;
}

function ApplicantDetails({ role }: ApplicantDetailsProps) {
    const userCanVote = canVote(role);
    const userCanDecide = canDecide(role);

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

    //The current user's vote before it is submitted
    const [myVote, setMyVote] = useState<"accept" | "reject">("accept");

    const [loading, setLoading] = useState(true);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [actionError, setActionError] = useState<string | null>(null);
    const [saving, setSaving] = useState(false);

    async function loadAll() {
        if (!campusID) return;
        try {
            const programs = await apiFetch<Program[]>("/programs/");
            if (programs.length === 0) {
                setLoadError("No programme found.");
                return;
            }
            const programId = programs[0].id;

            const list = await apiFetch<ApplicantListRow[]>(`/applicants/list/${programId}`);
            const row = list.find((r) => r.student_number === campusID);
            if (!row) {
                setLoadError(`No applicant found with Campus ID ${campusID}.`);
                return;
            }
            setListRow(row);

            const full = await apiFetch<ApplicantFull>(`/applicants/${row.id}`);
            setApplicant(full);

            setMarks(await apiFetch<MarkRow[]>(`/marks/applicant/${row.id}`));

            // No criteria for this pathway yet is a normal state, not an error
            try {
                setCriteria(await apiFetch<CriteriaRow>(`/criteria/${programId}/${full.source}`));
            } catch {
                setCriteria(null);
            }

            if (row.application_id) {
                setVotesData(await apiFetch<VotesResponse>(
                    `/committee-votes/application/${row.application_id}`
                ));

                // No decision recorded yet is a normal state, not an error
                try {
                    setDecision(await apiFetch<DecisionRow>(`/decisions/application/${row.application_id}`));
                } catch {
                    setDecision(null);
                }
            }
        } catch (err) {
            setLoadError(
                err instanceof ApiError ? err.message : "Could not load applicant. Is the backend running?"
            );
        } finally {
            setLoading(false);
        }
    }

    useEffect(() => {
        loadAll();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [campusID]);

    //Save final decision — stored exactly as written, e.g. "Conditional Offer"
    async function handleDecision(newDecision: string) {
        if (!listRow?.application_id) return;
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
            await loadAll();
        } catch (err) {
            setActionError(err instanceof ApiError ? err.message : "Could not save the decision.");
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

    //Committee results — only final once the committee's decision is recorded
    let committeeResults = "Pending";
    if (decision?.decision_type === "committee_vote") {
        if (decision.decision_status.startsWith("Deny")) {
            committeeResults = "Reject";
        }
        else if (decision.decision_status !== "Under Review") {
            committeeResults = "Accept";
        }
    }

    //Voting closes once a final decision exists
    const votingIsClosed = decision !== null && decision.decision_status !== "Under Review";
    const showVoteInput =
        userCanVote &&
        !votesData?.current_user_has_voted &&
        !votingIsClosed &&
        isBorderline(listRow.average, criteria);

    const average = listRow.average !== null ? `${listRow.average}%` : "No verified marks yet";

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
                            Campus ID:{applicant.student_number}
                        </p>

                    </div>

                    {/*Personal information*/}
                    <div className="details-card">

                        <h2>Personal information</h2>

                        <div className="information-grid">
                            <div>
                                <span className="info-label">
                                    Email:
                                </span>

                                <span className="info-value">
                                    {applicant.email ?? "—"}
                                </span>

                                {applicant.source === "csc06" && (
                                    <>
                                        <span className="info-label">
                                            Institution:
                                        </span>

                                        <span className="info-value">
                                            {applicant.institution ?? "—"}
                                        </span>
                                    </>
                                )}
                            </div>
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
                                {listRow.application_status?.replace(/_/g, " ") ?? "—"}
                            </span>

                        </div>
                    </div>
                    {/*Marks */}
                    <div className="details-card">

                            <h2>Academic results</h2>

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

                                <p>{applicant.motivation_text ?? "—"}</p>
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

                           <h3>Committee Votes</h3>

                            <div className="vote-grid">
                                {votes.length === 0 && <span>No votes cast yet.</span>}

                                {votes.map((vote, index) => (
                                    <div className="vote-member" key={vote.voter_id}>
                                        <label>Member {index + 1} ({vote.voter_name}): </label>
                                        <span>{vote.vote === "accept" ? "Accept" : "Reject"}</span>
                                    </div>
                                ))}

                                {showVoteInput && (
                                    <div className="vote-member">
                                        <label>Your vote: </label>
                                        <select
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

                     {/*Final decion */}
                    <div className="details-card decision-card">
                        <h2>Admission Decision</h2>

                        <p>
                            Current decision:
                        </p>

                        <span className="decision-status">
                            {decision?.decision_status ?? "Pending"}
                        </span>

                        {actionError && <p className="error-message">{actionError}</p>}

                    {userCanDecide && (
                        <div className="decision-buttons">

                            <button
                                className="decision-button"
                                disabled={saving}
                                onClick={() =>
                                    handleDecision("Conditional Offer")
                                }
                            >
                                Conditional Offer
                            </button>

                            <button
                                className="decision-button"
                                disabled={saving}
                                onClick={() =>
                                    handleDecision("Firm Offer")
                                }
                            >
                                Firm Offer
                            </button>

                            <button
                                className="decision-button reject-button"
                                disabled={saving}
                                onClick={() =>
                                    handleDecision("Deny: Not competitive")
                                }
                            >
                                Reject
                            </button>

                        </div>
                    )}
                </div>

            </main>
        </div>

    )

}

export default ApplicantDetails;
