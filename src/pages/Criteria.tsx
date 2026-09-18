import { useEffect, useState } from "react";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { canEditCriteria, canViewCriteria } from "../types";
// ADDED: shared API client, same one every other wired page uses.
import { apiFetch, ApiError } from "../api/client";

// ADDED: matches GET /api/criteria/{program_id}, one row per pathway.
interface CriteriaRow {
  id: number;
  program_id: number;
  source: "csc05" | "csc06";
  threshold_accept: number;
  threshold_reject: number;
  weighting_rules: { included_courses?: string[] } | null;
}

interface Program {
  id: number;
  name: string;
  code: string;
}

// ADDED: matches GET /api/criteria/{program_id}/{source}/qualification-summary —
// how many of THIS pathway's applicants fall each side of the thresholds that
// are actually saved right now.
interface QualificationSummary {
  source: string;
  threshold_accept: number;
  threshold_reject: number;
  applicants_total: number;
  accept_count: number;
  borderline_count: number;
  reject_count: number;
  not_yet_ranked_count: number;
}

interface CriteriaProps {
  role: Role;
}

// CHANGED: was DEFAULT_CRITERIA, a hardcoded local object with fake
// starting numbers (82/70, 75/65). There is no meaningful "default" — a
// programme either has criteria set on the backend or it doesn't, and the
// page now reflects whichever is actually true.
const PATHWAYS: { value: "csc05" | "csc06"; label: string }[] = [
  { value: "csc05", label: "CSC05 — Internal Students" },
  { value: "csc06", label: "CSC06 — External Students" },
];

function Criteria({ role }: CriteriaProps) {
  const isEditor = canEditCriteria(role);
  const isViewer = canViewCriteria(role);

  const [programId, setProgramId] = useState<number | null>(null);

  // The real criteria rows as last fetched/saved from the backend — the
  // source of truth for what's "Current".
  const [criteriaRows, setCriteriaRows] = useState<Record<string, CriteriaRow | null>>({
    csc05: null,
    csc06: null,
  });

  // Editable draft values per pathway, separate from criteriaRows so typing
  // in the form doesn't change what "Current Criteria" displays until Save
  // actually succeeds.
  const [drafts, setDrafts] = useState<Record<string, { accept: string; reject: string }>>({
    csc05: { accept: "", reject: "" },
    csc06: { accept: "", reject: "" },
  });

  // ADDED: per-pathway qualifying counts, fetched alongside the criteria and
  // refreshed after every successful save so the numbers always reflect the
  // thresholds currently stored, not the ones being typed.
  const [summaries, setSummaries] = useState<Record<string, QualificationSummary | null>>({
    csc05: null,
    csc06: null,
  });

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveMessage, setSaveMessage] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  // Which pathway is mid-save, so only that button shows "Saving..." — not both.
  const [saving, setSaving] = useState<string | null>(null);

  // ADDED: fetches one pathway's qualifying counts. A 404 means that pathway
  // has no criteria saved yet, which is a normal state (the card shows the
  // "not set" message instead), so it clears the counts rather than erroring.
  async function refreshSummary(id: number, pathway: string) {
    try {
      const summary = await apiFetch<QualificationSummary>(
        `/criteria/${id}/${pathway}/qualification-summary`
      );
      setSummaries((current) => ({ ...current, [pathway]: summary }));
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setSummaries((current) => ({ ...current, [pathway]: null }));
        return;
      }
      throw err;
    }
  }

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const programs = await apiFetch<Program[]>("/programs/");
        if (cancelled) return;

        if (programs.length === 0) {
          setLoadError("No programme found. Create a programme before setting criteria.");
          setLoading(false);
          return;
        }

        const firstProgramId = programs[0].id;
        setProgramId(firstProgramId);

        // Single call returns BOTH pathways' rows — see routers/criteria.py's
        // list_criteria, built specifically so this page doesn't need two requests.
        const rows = await apiFetch<CriteriaRow[]>(`/criteria/${firstProgramId}`);
        if (cancelled) return;

        const byPathway: Record<string, CriteriaRow | null> = { csc05: null, csc06: null };
        const draftValues: Record<string, { accept: string; reject: string }> = {
          csc05: { accept: "", reject: "" },
          csc06: { accept: "", reject: "" },
        };
        for (const row of rows) {
          byPathway[row.source] = row;
          draftValues[row.source] = {
            accept: String(row.threshold_accept),
            reject: String(row.threshold_reject),
          };
        }
        setCriteriaRows(byPathway);
        setDrafts(draftValues);

        // Counts only exist for pathways that actually have criteria saved.
        await Promise.all(
          rows.map((row) => refreshSummary(firstProgramId, row.source))
        );
      } catch (err) {
        if (cancelled) return;
        setLoadError(
          err instanceof ApiError ? err.message : "Could not load criteria. Is the backend running?"
        );
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    load();
    return () => {
      cancelled = true;
    };
  }, []);

  function updateDraft(pathway: string, field: "accept" | "reject", value: string) {
    setDrafts((current) => ({
      ...current,
      [pathway]: { ...current[pathway], [field]: value },
    }));
  }

  // CHANGED: this used to just set local state and show a message — nothing
  // ever reached the backend, so refreshing the page silently discarded
  // every "saved" change. It now calls the real endpoint, and distinguishes
  // creating a pathway's criteria for the first time (POST) from updating
  // one that already exists (PATCH) — a new programme has neither pathway
  // set yet, so both cases are real.
  async function handleSave(pathway: "csc05" | "csc06") {
    if (!isEditor || programId === null) return;

    const draft = drafts[pathway];
    const accept = Number(draft.accept);
    const reject = Number(draft.reject);

    if (Number.isNaN(accept) || Number.isNaN(reject)) {
      setErrorMessage("Thresholds must be numbers.");
      setTimeout(() => setErrorMessage(""), 3000);
      return;
    }
    if (accept <= reject) {
      setErrorMessage("Accept threshold must be greater than reject threshold.");
      setTimeout(() => setErrorMessage(""), 3000);
      return;
    }

    setSaving(pathway);
    setErrorMessage("");

    try {
      const existing = criteriaRows[pathway];
      let updated: CriteriaRow;

      if (existing) {
        // Only the fields that actually changed are sent — CriteriaUpdate
        // now supports true partial updates (see schemas/criteria.py), so
        // there's no need to resend both thresholds every time.
        const body: Record<string, number> = {};
        if (accept !== existing.threshold_accept) body.threshold_accept = accept;
        if (reject !== existing.threshold_reject) body.threshold_reject = reject;

        if (Object.keys(body).length === 0) {
          setSaveMessage(`${pathway.toUpperCase()} — no changes to save.`);
          setTimeout(() => setSaveMessage(""), 3000);
          setSaving(null);
          return;
        }

        updated = await apiFetch<CriteriaRow>(`/criteria/${programId}/${pathway}`, {
          method: "PATCH",
          body,
        });
      } else {
        updated = await apiFetch<CriteriaRow>("/criteria/", {
          method: "POST",
          body: {
            program_id: programId,
            source: pathway,
            threshold_accept: accept,
            threshold_reject: reject,
            weighting_rules: null,
          },
        });
      }

      setCriteriaRows((current) => ({ ...current, [pathway]: updated }));
      // ADDED: the save just re-evaluated this pathway on the backend, so the
      // qualifying counts below are now stale — refetch them for this pathway
      // only (the other pathway's applicants were deliberately untouched).
      await refreshSummary(programId, pathway);
      // CHANGED: mentions recalculation explicitly. A threshold change
      // genuinely re-evaluates every application on this pathway on the
      // backend (criteria_service.recalculate_all_decisions) — the old
      // message ("saved successfully!") didn't say that, and it matters:
      // this isn't a cosmetic save, it can change real decisions.
      setSaveMessage(
        `${pathway.toUpperCase()} criteria saved. Applications on this pathway have been re-evaluated.`
      );
      setTimeout(() => setSaveMessage(""), 4000);
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : "Save failed. Please try again.");
      setTimeout(() => setErrorMessage(""), 4000);
    } finally {
      setSaving(null);
    }
  }

  function handleReset(pathway: "csc05" | "csc06") {
    const existing = criteriaRows[pathway];
    setDrafts((current) => ({
      ...current,
      [pathway]: existing
        ? { accept: String(existing.threshold_accept), reject: String(existing.threshold_reject) }
        : { accept: "", reject: "" },
    }));
    setErrorMessage("");
  }

  if (!isViewer) {
    return (
      <div className="app">
        <Sidebar role={role} active="criteria" />
        <main className="main">
          <div className="page-header">
            <p className="page-subheader">Honours Admissions</p>
            <h1>Admissions Criteria</h1>
          </div>
          <div className="permission-denied">
            <p>You don't have permission to view admissions criteria.</p>
          </div>
        </main>
      </div>
    );
  }

  const renderPathwayCard = (pathway: "csc05" | "csc06", title: string) => {
    const existing = criteriaRows[pathway];
    const draft = drafts[pathway];
    const summary = summaries[pathway];

    return (
      <div className="program-criteria-card" key={pathway}>
        <h2>{title}</h2>

        <div className="criteria-section-current">
          <h3>Current Criteria</h3>
          {existing ? (
            <div className="threshold-info">
              <div className="threshold-item">
                <label>Accept Threshold:</label>
                <p className="threshold-value">{existing.threshold_accept}%</p>
              </div>
              <div className="threshold-item">
                <label>Reject Threshold:</label>
                <p className="threshold-value">{existing.threshold_reject}%</p>
              </div>

              {/* ADDED: how many of THIS pathway's applicants actually fall
                  each side of the thresholds above, as they stand now. */}
              {summary && (
                <>
                  <div className="threshold-item">
                    <label>Qualify to Accept:</label>
                    <p className="threshold-value">
                      {summary.accept_count} of {summary.applicants_total} applicants
                    </p>
                  </div>
                  <div className="threshold-item">
                    <label>Borderline (committee review):</label>
                    <p className="threshold-value">
                      {summary.borderline_count} of {summary.applicants_total} applicants
                    </p>
                  </div>
                  <div className="threshold-item">
                    <label>Qualify to Reject:</label>
                    <p className="threshold-value">
                      {summary.reject_count} of {summary.applicants_total} applicants
                    </p>
                  </div>
                  {summary.not_yet_ranked_count > 0 && (
                    <div className="threshold-item">
                      <label>Not yet rankable (no verified marks):</label>
                      <p className="threshold-value">
                        {summary.not_yet_ranked_count} of {summary.applicants_total} applicants
                      </p>
                    </div>
                  )}
                </>
              )}
            </div>
          ) : (
            // ADDED: a pathway with no criteria yet is a real, valid state
            // now (e.g. a brand new programme) — not something the old
            // hardcoded defaults could ever show.
            <p>No criteria set yet for this pathway.</p>
          )}
        </div>

        {isEditor && (
          <div className="criteria-section-edit">
            <h3>{existing ? "Edit Criteria" : "Set Criteria"}</h3>
            <div className="edit-form">
              <div className="form-group">
                <label htmlFor={`${pathway}-accept-threshold`}>Accept Threshold (%):</label>
                <input
                  id={`${pathway}-accept-threshold`}
                  type="number"
                  min="0"
                  max="100"
                  value={draft.accept}
                  onChange={(e) => updateDraft(pathway, "accept", e.target.value)}
                  className="form-input"
                />
              </div>

              <div className="form-group">
                <label htmlFor={`${pathway}-reject-threshold`}>Reject Threshold (%):</label>
                <input
                  id={`${pathway}-reject-threshold`}
                  type="number"
                  min="0"
                  max="100"
                  value={draft.reject}
                  onChange={(e) => updateDraft(pathway, "reject", e.target.value)}
                  className="form-input"
                />
              </div>

              <div className="form-buttons">
                <button
                  type="button"
                  className="btn-save"
                  onClick={() => handleSave(pathway)}
                  disabled={saving === pathway}
                >
                  {saving === pathway ? "Saving..." : `Save ${pathway.toUpperCase()} Criteria`}
                </button>
                <button type="button" className="btn-reset" onClick={() => handleReset(pathway)}>
                  Reset
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="app">
      <Sidebar role={role} active="criteria" />
      <main className="main">
        <div className="page-header">
          <p className="page-subheader">Honours Admissions</p>
          <h1>Admissions Criteria</h1>
        </div>

        {loading && <p>Loading criteria...</p>}
        {loadError && <div className="error-message">{loadError}</div>}
        {saveMessage && <div className="success-message">{saveMessage}</div>}
        {errorMessage && <div className="error-message">{errorMessage}</div>}

        {!loading && !loadError && (
          <div className="criteria-container-programs">
            {PATHWAYS.map((p) => renderPathwayCard(p.value, p.label))}
          </div>
        )}
      </main>
    </div>
  );
}

export default Criteria;