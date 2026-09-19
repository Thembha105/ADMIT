import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { apiFetch, ApiError } from "../api/client";

//Applicant detail fields
interface ApplicantFull {
  id: number;
  student_number: string;
  first_name: string;
  last_name: string;
  email: string | null;
  source: "csc05" | "csc06";
  institution: string | null;
  motivation_text: string | null;
  motivation_included_in_review: boolean;
}

// Reusese list endpoint Applicants.tsx already uses 
interface ApplicantListRow {
  id: number;
  student_number: string;
  application_id: number | null;
  application_status: string | null;
  decision_status: string | null;
  average: number | null;
  marks_count: number;
}

interface MarkRow {
  id: number;
  source: "uct" | "external";
  course_id: string | null;
  course_name: string | null;
  mark: number;
  verified: boolean;
  status: "pending_verification" | "verified" | "rejected" | null;
}

interface CriteriaRow {
  threshold_accept: number;
  threshold_reject: number;
}

interface VoteEntry {
  voter_id: number;
  voter_name: string;
  vote: "accept" | "reject";
  voted_at: string;
}

interface VotesResponse {
  votes: VoteEntry[];
  current_user_has_voted: boolean;
}

interface DecisionRow {
  decision_status: string;
  decision_type: string | null;
  decision_reason: string | null;
  decision_date: string;
}

interface Program {
  id: number;
}

interface ApplicantDetailsProps {
  role: Role;
}

// Mirrors ranking_service.classify_applicant's own logic exactly,
//  so page doesnt disagree with what backend computes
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
  const { campusID } = useParams(); // route param name kept from the original — this is a student_number
  const navigate = useNavigate();
  const [selectedConvenerDecision, setSelectedConvenerDecision] = useState("");
  const [applicant, setApplicant] = useState<ApplicantFull | null>(null);
  const [listRow, setListRow] = useState<ApplicantListRow | null>(null);
  const [marks, setMarks] = useState<MarkRow[]>([]);
  const [criteria, setCriteria] = useState<CriteriaRow | null>(null);
  const [votesData, setVotesData] = useState<VotesResponse | null>(null);
  const [decision, setDecision] = useState<DecisionRow | null>(null);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [voteError, setVoteError] = useState<string | null>(null);
  const [isVoting, setIsVoting] = useState(false);
  

  async function loadAll() {
    if (!campusID) return;
    try {
      const programs = await apiFetch<Program[]>("/programs/");
      if (programs.length === 0) {
        setLoadError("No programme found.");
        setLoading(false);
        return;
      }
      const programId = programs[0].id;

      // Reuses the same composite endpoint Applicants.tsx uses (average, application_id and status)
      const list = await apiFetch<ApplicantListRow[]>(`/applicants/list/${programId}`);
      const row = list.find((r) => r.student_number === campusID);
      if (!row) {
        setLoadError(`No applicant found with student number ${campusID}.`);
        setLoading(false);
        return;
      }
      setListRow(row);

      const full = await apiFetch<ApplicantFull>(`/applicants/${row.id}`);
      setApplicant(full);

      const applicantMarks = await apiFetch<MarkRow[]>(`/marks/applicant/${row.id}`);
      setMarks(applicantMarks);

      // Criteria may not exist yet for this pathway 
      try {
        const c = await apiFetch<CriteriaRow>(`/criteria/${programId}/${full.source}`);
        setCriteria(c);
      } catch {
        setCriteria(null);
      }

      if (row.application_id) {
        const votes = await apiFetch<VotesResponse>(
          `/committee-votes/application/${row.application_id}`
        );
        setVotesData(votes);

        try {
          const d = await apiFetch<DecisionRow>(`/decisions/application/${row.application_id}`);
          setDecision(d);
        } catch {
          setDecision(null); // no decision recorded yet 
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

 
async function handleConvenerDecision(
  status: "accepted" | "conditionally_accepted" | "rejected",
  reason: string,
  conditionText: string | null = null
) {
  if (!listRow?.application_id) return;

  setIsVoting(true);
  setVoteError(null);

  try {
    await apiFetch("/decisions/", {
      method: "POST",
      body: {
        application_id: listRow.application_id,
        decision_status: status,
        decision_type: "convener_decision",
        decision_reason: reason,
        condition_text: conditionText,
      },
    });

    await loadAll();
  } catch (err) {
    setVoteError(
      err instanceof ApiError
        ? err.message
        : "Could not record the decision."
    );
  } finally {
    setIsVoting(false);
  }
}

  async function handleVote(vote: "accept" | "reject") {
    if (!listRow?.application_id) return;
    setIsVoting(true);
    setVoteError(null);
    try {
      await apiFetch(`/committee-votes/application/${listRow.application_id}?vote=${vote}`, {
        method: "POST",
      });
      // Re-fetch rather than update local state by hand — the vote may have
      // just completed quorum and produced a real decision server-side,
      // which local state has no way to predict correctly.
      await loadAll();
    } catch (err) {
      setVoteError(err instanceof ApiError ? err.message : "Could not record your vote.");
    } finally {
      setIsVoting(false);
    }
  }

  if (loading) {
    return (
      <div className="app">
        <Sidebar role={role} active="applicants" />
        <main className="main">
          <p>Loading applicant...</p>
        </main>
      </div>
    );
  }

  if (loadError || !applicant || !listRow) {
    return (
      <div className="app">
        <Sidebar role={role} active="applicants" />
        <main className="main">
          <button className="back-button" onClick={() => navigate("/applicants")}>
            Back to Applicants
          </button>
          <p className="error-message">{loadError ?? "Applicant not found."}</p>
        </main>
      </div>
    );
  }

//Different decisions by convener
  function getDecisionLabel(decision: DecisionRow) {
    if (decision.decision_reason === "Firm offer") {
        return "Firm Offer";
    }

    if (decision.decision_reason === "Conditional offer") {
        return "Conditional Offer";
    }

    if (
        decision.decision_reason ===
        "Conditional offer: change application from CSC05 to CSC06"
    ) {
        return "Conditional Offer: Change application from CSC05 to CSC06";
    }

    if (decision.decision_reason === "Not competitive") {
        return "Deny: Not Competitive";
    }

    if (
        decision.decision_reason ===
        "Requirements not met: duplicate application for CS"
    ) {
        return "Deny: Requirements Not Met (Duplicate Application for CS)";
    }

    return decision.decision_reason ?? "No decision recorded";
}

  const classification = classify(listRow.average, criteria);
  // Only a borderline classification needs committee review — and only while no decision has been recorded yet.
  // Once a decision exists (quorum was reached), voting is closed.
  // A decision closes voting once it is FINAL. 
const votingIsClosed = decision !== null && decision.decision_status !== "under_review";
const needsCommitteeReview = classification === "borderline" && !votingIsClosed;

const committeeHasDecided = decision?.decision_type === "committee_vote";

  return (
    <div className="app">
      <Sidebar role={role} active="applicants" />
      <main className="main">
        <button 
          className="back-button" 
          onClick={() => navigate("/applicants")}
          >
            Back to Applicants
        </button>

        <div className="applicant-header">
          <h1>Applicant Details</h1>
          <h2>{applicant.first_name} {applicant.last_name}</h2>
          <p className="applicant-id-large">Student Number: {applicant.student_number}</p>
        </div>

        <div className="details-card">
          <h2>Personal Information</h2>
          <div className="information-grid">
            <span className="info-label">First Name:</span>
            <span className="info-value">{applicant.first_name}</span>
            <span className="info-label">Last Name:</span>
            <span className="info-value">{applicant.last_name}</span>
            <span className="info-label">Student number:</span>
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

        <div className="details-card">
          <h2>Application</h2>
          <div className="information-grid">
            <span className="info-label">Pathway:</span>
            <span className="info-value">{applicant.source.toUpperCase()}</span>
            <span className="info-label">Status:</span>
            <span className="info-value">
              {listRow.application_status?.replace(/_/g, " ") ?? "—"}
            </span>
          </div>
        </div>

        <div className="details-card">
          <h2>Academic Results</h2>
          {marks.length === 0 ? (
            <p>No marks on file yet.</p>
          ) : (
            <div className="information-grid">
              {marks.map((m) => (
                <>
                  <span className="info-label" key={`${m.id}-label`}>
                    {m.course_id ?? m.course_name}
                    {m.status !== "verified" && (
                      <em> ({m.status?.replace(/_/g, " ")}, not counted)</em>
                    )}
                  </span>
                  <span className="info-value" key={`${m.id}-value`}>{m.mark}%</span>
                </>
              ))}
              <span className="info-label"><strong>Average (verified only)</strong></span>
              <span className="info-value">
                <strong>{listRow.average !== null ? `${listRow.average}%` : "No verified marks yet"}</strong>
              </span>
            </div>
          )}
        </div>
 
          <div className="details-card">
            <h2>Motivation</h2>
            <p>{applicant.motivation_text ?? "No motivation submitted."}</p>
          </div>
        

        <div className="details-card">
          <h2>Committee Review</h2>

          {classification === "no_criteria" && (
            <p>No admission criteria set yet for this pathway — nothing to classify against.</p>
          )}
          {classification === "no_verified_marks" && (
            <p>This applicant has no verified marks yet, so cannot be classified.</p>
          )}
          {(classification === "accept" || classification === "reject") && (
            <p>
              Average of {listRow.average}% is {classification === "accept" ? "above" : "at or below"}{" "}
              the {classification === "accept" ? "accept" : "reject"} threshold — automatically{" "}
              <strong>{classification}ed</strong>. No committee review required.
            </p>
          )}

          {classification === "borderline" && (
            <>
              <p>
                Average of {listRow.average}% falls between the reject and accept thresholds —
                committee review required.
              </p>

              {votingIsClosed && (
                <p>
                    <strong>
                    {decision?.decision_type === "convener_decision"
                        ? "The convener has already decided this application — no further voting is needed."
                        : "A final decision has already been recorded for this application."}
                    </strong>
                </p>
              )}

              <h4>Votes so far</h4>
              {votesData && votesData.votes.length > 0 ? (
                <ul>
                  {votesData.votes.map((v) => (
                    <li key={v.voter_id}>
                      {v.voter_name}: <strong>{v.vote}</strong>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>No votes cast yet.</p>
              )}

              {voteError && <p className="error-message">{voteError}</p>}

              {role === "committee_member" && needsCommitteeReview && (
                votesData?.current_user_has_voted ? (
                  <p><em>You have already voted on this application.</em></p>
                ) : (
                  <div className="decision-buttons">
                    <button
                      className="decision-button"
                      disabled={isVoting}
                      onClick={() => handleVote("accept")}
                    >
                      Vote Accept
                    </button>
                    <button
                      className="decision-button reject-button"
                      disabled={isVoting}
                      onClick={() => handleVote("reject")}
                    >
                      Vote Reject
                    </button>
                  </div>
                )
              )}
            </>
          )}
        </div>

        {role === "convener" && classification === "borderline" && (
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
                disabled={isVoting}
              >
                <option value="">
                  Select a decision
                </option>

                <option value="firm_offer">
                  Firm Offer
                </option>

                <option value="conditional_offer">
                  Conditional Offer
                </option>

                <option value="change_to_csc06">
                  Conditional Offer: Change application from CSC05 to CSC06
                </option>

                <option value="not_competitive">
                  Deny: Not Competitive
                </option>

                <option value="requirements_not_met">
                  Deny: Requirements Not Met (Duplicate Application for CS)
                </option>
              </select>

              {voteError && (
        <p className="error-message">
          {voteError}
        </p>
      )}


      <button
        className="convener-submit-button"
        disabled={
          isVoting ||
          selectedConvenerDecision === ""
        }
        onClick={() => {

          if (selectedConvenerDecision === "firm_offer") {

            handleConvenerDecision(
              "accepted",
              "Firm offer"
            );

          } else if (
            selectedConvenerDecision === "conditional_offer"
          ) {

            handleConvenerDecision(
              "conditionally_accepted",
              "Conditional offer",
              null
            );

          } else if (
            selectedConvenerDecision === "change_to_csc06"
          ) {

            handleConvenerDecision(
              "conditionally_accepted",
              "Conditional offer: change application from CSC05 to CSC06",
              "Change application from CSC05 to CSC06"
            );

          } else if (
            selectedConvenerDecision === "not_competitive"
          ) {

            handleConvenerDecision(
              "rejected",
              "Not competitive"
            );

          } else if (
            selectedConvenerDecision === "requirements_not_met"
          ) {

            handleConvenerDecision(
              "rejected",
              "Requirements not met: duplicate application for CS"
            );

          }
        }}
      >
        {isVoting
          ? "Recording Decision..."
          : committeeHasDecided
            ? "Record Convener Decision"
            : "Submit Decision"}
      </button>

      </div>
    </div>
    )}

        {decision && decision.decision_status !== "under_review" && (
          <div className="details-card decision-card">
              <h2>Admission Decision</h2>
              <span className="decision-status">{getDecisionLabel(decision)}</span>
              <p><em>Recorded {new Date(decision.decision_date).toLocaleString()}</em></p>
          </div>
        )}
      </main>
    </div>
  );
}

export default ApplicantDetails;