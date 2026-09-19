import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { apiFetch, ApiError } from "../api/client";

// ══════════════════════════════════════════════════════════════════
// Types — matching real backend response shapes, not invented fields.
// The old version had `citizenship`, hardcoded course columns, and a
// fabricated transcript filename — none of which exist on the backend.
// ══════════════════════════════════════════════════════════════════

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

// Comes from the same composite list endpoint Applicants.tsx already uses —
// reused here rather than building a second endpoint, since it already
// carries application_id, average, and status in one call.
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

// CHANGED: replaces CriteriaRow. This page used to fetch the raw threshold
// numbers and run its own copy of the accept/reject/borderline comparison
// (see the removed classify() function below) — a second, hand-written
// implementation of ranking_service.classify_applicant()'s exact rule that
// nothing enforced stayed in sync with the real one. Now the page fetches
// the backend's own already-computed answer instead: `status` here IS
// ranking_service's classification, not a value this page recomputes.
interface RankedApplicantRow {
  applicant_id: number;
  name: string | null;
  average: number | null;
  rank: number;
  status: "accept" | "reject" | "borderline" | "no_criteria" | "no_verified_marks";
  decision_reason: string | null;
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

function ApplicantDetails({ role }: ApplicantDetailsProps) {
  const { campusID } = useParams(); // route param name kept from the original — this is a student_number
  const navigate = useNavigate();
  const [overrideReason, setOverrideReason] = useState("");
  const [applicant, setApplicant] = useState<ApplicantFull | null>(null);
  const [listRow, setListRow] = useState<ApplicantListRow | null>(null);
  const [marks, setMarks] = useState<MarkRow[]>([]);
  // CHANGED: holds the backend's own computed verdict directly, rather than
  // raw thresholds this page used to compare against itself.
  const [classification, setClassification] = useState<RankedApplicantRow["status"] | null>(null);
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

      // Reuses the same composite endpoint Applicants.tsx uses — gives us
      // average, application_id and status without a second bespoke call.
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

      // CHANGED: fetches the backend's real classification instead of the
      // raw threshold row this page used to compare against itself. Same
      // endpoint Decisions.tsx's ranked view uses — pulling one applicant's
      // entry out of the program-wide list rather than adding a new
      // single-applicant endpoint, since this one already exists and
      // already returns exactly the field (`status`) this page needs.
      // Absence of criteria for this pathway still surfaces correctly:
      // ranking_service.classify_applicant returns "no_criteria" as a real
      // status value in that case, not an error — so no separate try/catch
      // is needed here the way the old criteria fetch needed one for its 404.
      const ranked = await apiFetch<RankedApplicantRow[]>(
        `/decisions/program/${programId}/ranked-applicants`
      );
      const ownRanking = ranked.find((r) => r.applicant_id === row.id);
      setClassification(ownRanking?.status ?? null);

      if (row.application_id) {
        const votes = await apiFetch<VotesResponse>(
          `/committee-votes/application/${row.application_id}`
        );
        setVotesData(votes);

        try {
          const d = await apiFetch<DecisionRow>(`/decisions/application/${row.application_id}`);
          setDecision(d);
        } catch {
          setDecision(null); // no decision recorded yet — normal, not an error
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

  async function handleConvenerDecision(status: "accepted" | "rejected") {
  if (!listRow?.application_id) return;
  setIsVoting(true);
  setVoteError(null);
  try {
    await apiFetch("/decisions/", {
      method: "POST",
      body: {
        application_id: listRow.application_id,
        decision_status: status,
        // "convener_decision" (not "convener_override") — the convener may
        // be deciding FIRST, with nothing to override. criteria_service's
        // recalculate_all_decisions checks for this exact value to avoid
        // overturning it automatically later.
        decision_type: "convener_decision",
        decision_reason:
          overrideReason.trim() ||
          (committeeHasDecided
            ? "Convener decision, overriding committee vote"
            : "Convener decision"),
        condition_text: null,
      },
    });
    setOverrideReason("");
    // Decisions are append-only — this new row becomes the latest, so it
    // supersedes any prior one without needing to edit or delete anything.
    await loadAll();
  } catch (err) {
    setVoteError(err instanceof ApiError ? err.message : "Could not record the decision.");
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

  // Points 3 + 7 of the spec: only a borderline classification needs
  // committee review — and only while no decision has been recorded yet.
  // Once a decision exists (quorum was reached), voting is closed.
  // A decision closes voting once it is FINAL. UNDER_REVIEW does not count —
// that's the system saying a human decision is still needed, which is what
// voting and convener decisions produce.
const votingIsClosed = decision !== null && decision.decision_status !== "under_review";
const needsCommitteeReview = classification === "borderline" && !votingIsClosed;
// Whether a convener acting now would be overriding an existing human
// judgement, or simply deciding first — changes both wording and the
// decision_reason recorded.
const committeeHasDecided = decision?.decision_type === "committee_vote";

  return (
    <div className="app">
      <Sidebar role={role} active="applicants" />
      <main className="main">
        <button className="back-button" onClick={() => navigate("/applicants")}>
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

        {applicant.motivation_text && (
          <div className="details-card">
            <h2>Motivation</h2>
            <p>{applicant.motivation_text}</p>
          </div>
        )}

        <div className="details-card">
          <h3>Committee Review</h3>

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
            <div className="details-card">
                <h3>Convener Decision</h3>
                <p>
                {committeeHasDecided
                    ? "The committee has voted. A decision recorded here overrides that outcome."
                    : "You can record a final decision directly. Doing so closes committee voting for this application."}
                </p>

                <div className="form-group">
                <label htmlFor="override-reason">Reason (optional):</label>
                <input
                    id="override-reason"
                    type="text"
                    className="form-input"
                    value={overrideReason}
                    onChange={(e) => setOverrideReason(e.target.value)}
                    placeholder="e.g. strong motivation letter"
                />
                </div>

                {voteError && <p className="error-message">{voteError}</p>}

                <div className="decision-buttons">
                <button className="decision-button" disabled={isVoting}
                    onClick={() => handleConvenerDecision("accepted")}>
                    {committeeHasDecided ? "Override: Accept" : "Decide: Accept"}
                </button>
                <button className="decision-button reject-button" disabled={isVoting}
                    onClick={() => handleConvenerDecision("rejected")}>
                    {committeeHasDecided ? "Override: Reject" : "Decide: Reject"}
                </button>
                </div>
            </div>
        )}

        {decision && decision.decision_status !== "under_review" && (
          <div className="details-card decision-card">
            <h2>Admission Decision</h2>
            <span className="decision-status">{decision.decision_status.replace(/_/g, " ")}</span>
            {decision.decision_reason && <p>{decision.decision_reason}</p>}
            <p><em>Recorded {new Date(decision.decision_date).toLocaleString()}</em></p>
          </div>
        )}
      </main>
    </div>
  );
}

export default ApplicantDetails;