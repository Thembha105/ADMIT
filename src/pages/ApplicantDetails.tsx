import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import "../index.css";

import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { apiFetch, ApiError } from "../api/client";

import { apiFetch, ApiError } from "../api/client";

// Applicant information returned by the backend
interface Applicant {
  id: number;
  student_number: string;
  first_name: string;
  last_name: string;

  email: string | null;
  citizenship: string | null;

  source: string | null;
  institution: string | null;

  application_id: number | null;
  application_status: string | null;

  decision_status: string | null;

  academic_plan: string | null;

  csc2001f: number | null;
  csc2002s: number | null;
  csc3002f: number | null;
  csc3003s: number | null;

  average: number | null;

  transcript: string | null;
  motivation: string | null;
}
// Committee vote
interface Vote {
  member_id: number;
  vote: "Accept" | "Reject";
  voted_at: string;
}

// Review information
interface Review {
  classification:
    | "ACCEPT"
    | "REJECT"
    | "BORDERLINE"
    | "PENDING";

  votes: Vote[];

  my_vote: "Accept" | "Reject" | null;

  accept_votes: number;
  reject_votes: number;

  total_votes: number;
}

// Backend response
interface ApplicantDetailsResponse {
  applicant: Applicant;
  review: Review;
}

// Props
interface ApplicantDetailsProps {
  role: Role;
}

type Decision =
  | "Firm Offer"
  | "Conditional Offer"
  | "Deny: Not competitive";

// ADDED: the backend doesn't send a committee size anywhere on Review, so
// this is hardcoded to match the original 3-member mockup. If a program
// can ever have a committee that isn't exactly 3 people, this needs to
// become a real field from the backend instead — the grid below draws
// exactly this many slots regardless of how many people actually exist.
const COMMITTEE_SIZE = 3;


// Component
function ApplicantDetails({
  role
}: ApplicantDetailsProps) {

  const userCanVote = canVote(role);
  const userCanDecide = canDecide(role);

  const { campusID } =
    useParams<{ campusID: string }>();

  const navigate = useNavigate();

  // State
  const [applicant, setApplicant] = useState<Applicant | null>(null);

  const [review, setReview] = useState<Review | null>(null);

  const [loading, setLoading] = useState(true);

  const [loadError, setLoadError] = useState<string | null>(null);

  const [voteError, setVoteError] = useState<string | null>(null);

  const [submittingVote, setSubmittingVote] = useState(false);

  const [submittingDecision, setSubmittingDecision] = useState(false);

  // Load applicant details
  useEffect(() => {
    let cancelled = false;
    
    async function loadApplicant() {
      if (!campusID) {
        setLoadError(
          "No applicant was specified."
        );
        setLoading(false);
        return;
      }

      try {
        setLoading(true);
        setLoadError(null);

        const data =
          await apiFetch<ApplicantDetailsResponse>(
            `/applicants/${campusID}/details`
          );

        if (cancelled) {
          return;
        }

        setApplicant(data.applicant);

        setReview(data.review);

      } catch (err) {

        if (cancelled) {
          return;
        }

        setLoadError(
          err instanceof ApiError
            ? err.message
            : "Could not load applicant details."
        );

      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    loadApplicant();

    return () => {
      cancelled = true;
    };

  }, [campusID]);

  // Submit committee vote
  async function handleVote(
    vote: "Accept" | "Reject"
  ) {

    if (!campusID) {
      return;
    }
  // Do not allow another vote from this member if vote already recorded.
    if (review?.my_vote) {
      return;
    }
  }

    //role that isn't allowed to vote at all shouldn't be able to trigger this
    if (!userCanVote) {
      return;
    }
  }

    try {
      setSubmittingVote(true);

      setVoteError(null);

      await apiFetch(
        `/applicants/${campusID}/votes`,
        {
          method: "POST",
          body: JSON.stringify({
            vote
          })
        }
      );


      /* Get the updated review from the backend */
      const updatedReview =
        await apiFetch<Review>(
          `/applicants/${campusID}/review`
        );

      setReview(updatedReview);

    } catch (err) {

      setVoteError(
        err instanceof ApiError
          ? err.message
          : "Could not submit vote."
      );

    } finally {
      setSubmittingVote(false);
    }
  }

  // Submit decision
  async function handleDecision(
    decision: Decision
  ) {

    if (!campusID) {
      return;
    }

    if (!userCanDecide) {
      return;
    }

    try {
      setSubmittingDecision(true);
      setLoadError(null);

      await apiFetch(
        `/applicants/${campusID}/decision`,
        {
          method: "POST",
          body: JSON.stringify({
            decision
          })
        }
      );

       /* Return to Applicants after the backend saves decision */
      navigate("/applicants");

    } catch (err) {

      setLoadError(
        err instanceof ApiError
          ? err.message
          : "Could not save the decision."
      );


    } finally {
      setSubmittingDecision(false);
    }
  }

  // Loading screen
  if (loading) {

    return (

      <div className="app">

        <Sidebar
          role={role}
          active="applicants"
        />

        <main className="main">

          <div className="page-header">

            <p className="page-subtitle">
              Honours Admissions
            </p>

            <h1>
              Applicant Details
            </h1>

            <p className="page-subtitle">
              Loading applicant...
            </p>

          </div>

        </main>

      </div>

    );

  }

  // Error screen
  if (loadError || !applicant) {

    return (

      <div className="app">

        <Sidebar
          role={role}
          active="applicants"
        />

        <main className="main">

          <button
            type="button"
            className="secondary-button"
            onClick={() =>
              navigate("/applicants")
            }
          >
            ← Back to Applicants
          </button>


          <div className="error-message">

            {loadError ||
              "Applicant could not be found."}

          </div>

        </main>

      </div>

    );

  }

  // Determine whether applicant is borderline
  const isBorderline =
    review?.classification === "BORDERLINE";

  const hasMajority = (review?.total_votes ?? 0) >= 2;

  const majorityIsAccept =
    !!review && review.accept_votes > review.reject_votes;

  // ADDED: precomputes the three slot categories the vote-grid below draws.
  // A slot is exactly one of:
  //   - "cast"    -> someone has already voted; always locked/read-only.
  //   - "you"     -> nobody has voted here yet, and it's your own vote to
  //                  cast right now; only this one slot is ever interactive.
  //   - "pending" -> nobody has voted here yet and it isn't you; locked
  //                  the same way a "cast" slot is, just with no value yet.
  // This mirrors the old mockup's per-member locking, but driven by real
  // vote data instead of local component state.
  const castVotes = review?.votes ?? [];
  const emptySlotCount = Math.max(COMMITTEE_SIZE - castVotes.length, 0);
  const currentUserHasOpenSlot =
    !!review && !review.my_vote && userCanVote && emptySlotCount > 0;
  const pendingOtherSlotCount = currentUserHasOpenSlot
    ? emptySlotCount - 1
    : emptySlotCount;

  // Render
  return (

    <div className="app">

      <Sidebar
        role={role}
        active="applicants"
      />

      <main className="main">

        <div className="page-header">

          <button
            type="button"
            className="secondary-button"
            onClick={() =>
              navigate("/applicants")
            }
          >
            ← Back to Applicants
          </button>


          <p className="page-subtitle">
            Honours Admissions
          </p>

          <h1>
            {applicant.first_name}{" "}
            {applicant.last_name}
          </h1>

          <p className="page-subtitle">

            Student Number:{" "}

            {applicant.student_number}

          </p>

        </div>


        {/* ERROR*/}
        {loadError && (

          <div className="error-message">
            {loadError}
          </div>

        )}

        {/*  APPLICANT INFORMATION */}
        <section className="details-card">

          <h2>
            Applicant Information
          </h2>

          <div className="information-grid">
            <div>
              <span className="info-label">
                First Name
              </span>

              <span className="info-value">
                {applicant.first_name}
              </span>
            </div>

            <div>
              <span className="info-label">
                Last Name
              </span>

              <span className="info-value">
                {applicant.last_name}
              </span>
            </div>


            <div>
              <span className="info-label">
                Student Number
              </span>

              <span className="info-value">
                {applicant.student_number}
              </span>
            </div>


            <div>
              <span className="info-label">
                Email
              </span>

              <span className="info-value">
                {applicant.email || "—"}
              </span>
            </div>

            <div>
              <span className="info-label">
                Citizenship
              </span>

              <span className="info-value">
                {applicant.citizenship || "—"}
              </span>
            </div>

            <div>
              <span className="info-label">
                Pathway
              </span>

              <span className="info-value">
                {applicant.source
                  ? applicant.source.toUpperCase()
                  : "—"}
              </span>
            </div>

            <div>
              <span className="info-label">
                Institution
              </span>

              <span className="info-value">
                {applicant.institution || "—"}
              </span>
            </div>

            <div>
              <span className="info-label">
                Academic Plan
              </span>

              <span className="info-value">
                {applicant.academic_plan || "—"}
              </span>
            </div>

          </div>

        </section>


        {/* APPLICATION STATUS */}

        <section className="details-card">

          <h2>
            Application
          </h2>


          <div className="information-grid">

            <div>

              <span className="info-label">
                Application Status
              </span>

              <span className="info-value">

                {applicant.application_status
                  ?.replace(/_/g, " ")
                  .replace(
                    /^\w/,
                    (c) => c.toUpperCase()
                  ) || "—"}

              </span>

            </div>

            <div>

              <span className="info-label">
                Decision
              </span>

              <span className="info-value">

                {applicant.decision_status
                  ?.replace(/_/g, " ")
                  .replace(
                    /^\w/,
                    (c) => c.toUpperCase()
                  ) || "Pending"}

              </span>

            </div>

          </div>

        </section>


        {/*  ACADEMIC INFORMATION */}

        <section className="details-card">

          <h2>
            Academic Information
          </h2>

          <div className="information-grid">

            <div>

              <span className="info-label">
                CSC2001F
              </span>

              <span className="info-value">
                {applicant.csc2001f ?? "—"}
              </span>

            </div>

            <div>

              <span className="info-label">
                CSC2002S
              </span>

              <span className="info-value">
                {applicant.csc2002s ?? "—"}
              </span>

            </div>

            <div>

              <span className="info-label">
                CSC3002F
              </span>

              <span className="info-value">
                {applicant.csc3002f ?? "—"}
              </span>

            </div>

            <div>

              <span className="info-label">
                CSC3003S
              </span>

              <span className="info-value">
                {applicant.csc3003s ?? "—"}
              </span>

            </div>

            <div>
              <span className="info-label">
                Verified Average
              </span>

              <span className="info-value">
                {applicant.average !== null
                  ? `${applicant.average}%`
                  : "—"}
              </span>
            </div>

          </div>

        </section>


        {/* DOCUMENTS */}
        <section className="details-card">

          <h2>
            Documents
          </h2>

          <div className="document-list">

            <div className="document-item">

              <span>
                Transcript
              </span>

              {applicant.transcript ? (

                <button
                  type="button"
                  className="secondary-button"
                  onClick={() =>
                    window.open(
                      `/api/documents/${applicant.transcript}`,
                      "_blank"
                    )
                  }
                >
                  View
                </button>

              ) : (

                <span>
                  Not available
                </span>

              )}

            </div>

            <div className="document-item">

              <span>
                Motivation
              </span>

              {applicant.motivation ? (

                <button
                  type="button"
                  className="secondary-button"
                  onClick={() =>
                    window.open(
                      `/api/documents/${applicant.motivation}`,
                      "_blank"
                    )
                  }
                >
                  View
                </button>

              ) : (

                <span>
                  Not available
                </span>

              )}

            </div>

          </div>

        </section>


        {/* BORDERLINE → COMMITTEE REVIEW */}
        {isBorderline && review && (
          <div className="details-card">

            <h3>Applicant Review</h3>

            <p className="review-description">
              This applicant has been classified as borderline according
              to the current admissions criteria — committee members vote
              below, and the decision is finalized once a majority is
              reached.
            </p>

            <div className="review-average">
              <span>Average</span>
              <span>
                {applicant.average !== null
                  ? `${applicant.average}%`
                  : "—"}
              </span>
            </div>

            <h3>Committee Votes</h3>

            {voteError && (
              <div className="error-message">
                {voteError}
              </div>
            )}

            {/* CHANGED: rebuilt as the same three-slot vote-grid the
                original mockup used, instead of a flat list of cast votes
                plus a separate "Your Vote" box. Every slot is one of:
                already-voted (locked text), your own open vote
                (interactive), or another member's still-pending vote
                (locked placeholder — you can't vote on their behalf, so
                it's never clickable). */}
            <div className="vote-grid">

              {castVotes.map((v) => (
                <div className="vote-member" key={`voted-${v.member_id}`}>
                  <label>Committee Member {v.member_id}: </label>
                  <span>{v.vote}</span>
                </div>
              ))}

              {currentUserHasOpenSlot && (
                <div className="vote-member">
                  <label>Your vote: </label>
                  <div className="decision-buttons">
                    <button
                      type="button"
                      className="decision-button"
                      disabled={submittingVote}
                      onClick={() => handleVote("Accept")}
                    >
                      {submittingVote ? "Submitting..." : "Accept"}
                    </button>

                    <button
                      type="button"
                      className="decision-button reject-button"
                      disabled={submittingVote}
                      onClick={() => handleVote("Reject")}
                    >
                      {submittingVote ? "Submitting..." : "Reject"}
                    </button>
                  </div>
                </div>
              )}

              {/* Slots for members who haven't voted and aren't you —
                  always locked, never a button or select here. */}
              {Array.from({ length: pendingOtherSlotCount }).map((_, i) => (
                <div className="vote-member" key={`pending-${i}`}>
                  <label>Committee Member: </label>
                  <span>Not yet voted</span>
                </div>
              ))}

            </div>

            {/* Tally + majority, reusing the same result box styling the
                original mockup used instead of the previously separate
                vote-count / vote-status blocks. */}
            <div className="committee-result">
              <span>Result:</span>
              <span
                className={
                  hasMajority
                    ? majorityIsAccept
                      ? "result-accept"
                      : "result-reject"
                    : ""
                }
              >
                {review.accept_votes} / {COMMITTEE_SIZE} accept,{" "}
                {review.reject_votes} / {COMMITTEE_SIZE} reject
                {hasMajority &&
                  ` → ${majorityIsAccept ? "ACCEPT" : "REJECT"}`}
              </span>
            </div>

            {/* finalize the decision once a majority exists */}
            {hasMajority && userCanDecide && (

              <div className="decision-buttons">
                {majorityIsAccept ? (
                  <>
                    <button
                      type="button"
                      className="decision-button"
                      disabled={submittingDecision}
                      onClick={() =>
                        handleDecision("Firm Offer")
                      }
                    >
                      Firm Offer
                    </button>

                    <button
                      type="button"
                      className="decision-button"
                      disabled={submittingDecision}
                      onClick={() =>
                        handleDecision("Conditional Offer")
                      }
                    >
                      Conditional Offer
                    </button>
                  </>

                ) : (

                  <button
                    type="button"
                    className="decision-button reject-button"
                    disabled={submittingDecision}
                    onClick={() =>
                      handleDecision("Deny: Not competitive")
                    }
                  >
                    Deny: Not competitive
                  </button>

                )}

              </div>

            )}

          </div>

        )}

        {/* ACCEPT / REJECT APPLICANT — no committee review at all for
            these applicants; the decision comes straight from the
            classification below. */}
        {!isBorderline && review && (

          <div className="details-card decision-card">

            <h2>
              Admission Decision
            </h2>

            {/* ADDED: makes explicit — rather than merely implicit from
                the absence of a vote-grid — that this applicant skips
                committee review entirely and the convener/admin decides
                directly from the classification. */}
            <p className="review-description">
              This applicant does not require committee review. The
              decision below is made directly by the convener, based on
              the classification the admissions criteria produced.
            </p>

            <p>
              Classification:{" "}
              <span className="decision-status">
                {review.classification}
              </span>
            </p>

            {review.classification === "ACCEPT" && userCanDecide && (

              <div className="decision-buttons">

                <button
                  type="button"
                  className="decision-button"
                  disabled={submittingDecision}
                  onClick={() =>
                    handleDecision(
                      "Firm Offer"
                    )
                  }
                >
                  Firm Offer
                </button>

                <button
                  type="button"
                  className="decision-button"
                  disabled={submittingDecision}
                  onClick={() =>
                    handleDecision(
                      "Conditional Offer"
                    )
                  }
                >
                  Conditional Offer
                </button>

              </div>

            )}

            {review.classification === "REJECT" && userCanDecide && (

              <div className="decision-buttons">

                <button
                  type="button"
                  className="decision-button reject-button"
                  disabled={submittingDecision}
                  onClick={() =>
                    handleDecision(
                      "Deny: Not competitive"
                    )
                  }
                >
                  Deny: Not competitive
                </button>

              </div>

            )}

            {review.classification === "PENDING" && (
              <p>
                A decision cannot be made yet because required academic information is missing.
              </p>
            )}

          </div>

        )}

      </main>

    </div>

  );
}

export default ApplicantDetails;
 