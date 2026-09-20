import { useEffect, useRef, useState } from "react";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { canEditCriteria } from "../types";
// shared API client, same one every other wired page uses.
import { apiFetch, ApiError } from "../api/client";

//  matches to GET /api/criteria/{program_id}, one row per pathway.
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


// how many of THIS pathway's applicants fall each side of the thresholds that are actually saved right now.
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


//max and min settings of threshold
const MAX_ACCEPT_THRESHOLD = 100;
const MIN_REJECT_THRESHOLD = 50;

// ADDED: the courses that can count toward an average ("which courses count"
// is part of the admissions criteria). No list saved means all four count.
const COURSES = ["CSC2001F", "CSC2002S", "CSC3002F", "CSC3003S"];

function coursesOf(row: CriteriaRow | null): string[] {
  return row?.weighting_rules?.included_courses ?? COURSES;
}

function sameCourses(a: string[], b: string[]): boolean {
  return a.length === b.length && [...a].sort().join() === [...b].sort().join();
}

interface Draft {
  accept: string;
  reject: string;
  courses: string[];
}

const EMPTY_DRAFT: Draft = { accept: "", reject: "", courses: COURSES };

const PATHWAYS: { value: "csc05" | "csc06"; label: string }[] = [
  { value: "csc05", label: "CSC05 - Internal Students" },
  { value: "csc06", label: "CSC06 - External Students" },
];

function Criteria({ role }: CriteriaProps) {
  // Every role can view this page; only the convener edits (see App.tsx / types.ts)
  const isEditor = canEditCriteria(role);

  const [programId, setProgramId] = useState<number | null>(null);

  // The real criteria rows as last fetched/saved from the backend the source of truth for what's "Current".
  const [criteriaRows, setCriteriaRows] = useState<Record<string, CriteriaRow | null>>({
    csc05: null,
    csc06: null,
  });

  // Editable draft values per pathway
  const [drafts, setDrafts] = useState<Record<string, Draft>>({
    csc05: EMPTY_DRAFT,
    csc06: EMPTY_DRAFT,
  });

  /* Per-pathway qualifying counts, fetched alongside the criteria and
   refreshed after every successful save so the numbers always reflect the
   thresholds currently stored, not the ones being typed.*/
  const [summaries, setSummaries] = useState<Record<string, QualificationSummary | null>>({
    csc05: null,
    csc06: null,
  });

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveMessage, setSaveMessage] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  // Which pathway is mid-save, so only that button pressed shows "Saving..." 
  const [saving, setSaving] = useState<string | null>(null);

  // ADDED: messages clear themselves after a few seconds. The timer is kept
  // so a newer message isn't cleared early by an older message's timer.
  const messageTimer = useRef<number | null>(null);
  function flash(kind: "saved" | "error", text: string, ms = 3000) {
    if (messageTimer.current !== null) window.clearTimeout(messageTimer.current);
    setSaveMessage(kind === "saved" ? text : "");
    setErrorMessage(kind === "error" ? text : "");
    messageTimer.current = window.setTimeout(() => {
      setSaveMessage("");
      setErrorMessage("");
    }, ms);
  }
  useEffect(() => () => {
    if (messageTimer.current !== null) window.clearTimeout(messageTimer.current);
  }, []);

  /*fetches one pathway's qualifying counts. CHANGED: never throws — the
   counts are extra information, so if they can't be loaded the card simply
   doesn't show them, instead of the whole page (or a save that actually
   worked) reporting an error. A 404 means no criteria saved yet.*/
  async function refreshSummary(id: number, pathway: string) {
    try {
      const summary = await apiFetch<QualificationSummary>(
        `/criteria/${id}/${pathway}/qualification-summary`
      );
      setSummaries((current) => ({ ...current, [pathway]: summary }));
    } catch {
      setSummaries((current) => ({ ...current, [pathway]: null }));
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

        // Single call returns BOTH pathways' rows 
        const rows = await apiFetch<CriteriaRow[]>(`/criteria/${firstProgramId}`);
        if (cancelled) return;

        const byPathway: Record<string, CriteriaRow | null> = { csc05: null, csc06: null };
        const draftValues: Record<string, Draft> = {
          csc05: EMPTY_DRAFT,
          csc06: EMPTY_DRAFT,
        };
        for (const row of rows) {
          byPathway[row.source] = row;
          draftValues[row.source] = {
            accept: String(row.threshold_accept),
            reject: String(row.threshold_reject),
            courses: coursesOf(row),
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

  function toggleCourse(pathway: string, course: string) {
    setDrafts((current) => {
      const courses = current[pathway].courses;
      const next = courses.includes(course)
        ? courses.filter((c) => c !== course)
        : COURSES.filter((c) => c === course || courses.includes(c));
      return { ...current, [pathway]: { ...current[pathway], courses: next } };
    });
  }

  /*calls the real endpoint, and distinguishes
   creating a pathway's criteria for the first time (POST) from updating
   one that already exists (PATCH) - a new programme has neither pathway
  set yet, so both cases are real.*/
  async function handleSave(pathway: "csc05" | "csc06") {
    if (!isEditor || programId === null) return;

    const draft = drafts[pathway];
    const accept = Number(draft.accept);
    const reject = Number(draft.reject);

    if (draft.accept.trim() === "" || draft.reject.trim() === "" ||
        Number.isNaN(accept) || Number.isNaN(reject)) {
      flash("error", "Thresholds must be numbers.");
      return;
    }
    /* the allowed range. The input boxes' min/max only limit the
     spinner arrows  a typed value can still go past them, so the range is
    checked here before anything is sent (and again on the backend).*/
    if (accept > MAX_ACCEPT_THRESHOLD) {
      flash("error", `Accept threshold cannot be more than ${MAX_ACCEPT_THRESHOLD}%.`);
      return;
    }
    if (reject < MIN_REJECT_THRESHOLD) {
      flash("error", `Reject threshold cannot be lower than ${MIN_REJECT_THRESHOLD}%.`);
      return;
    }
    if (accept <= reject) {
      flash("error", "Accept threshold must be greater than reject threshold.");
      return;
    }
    // Same rule the backend checks (criteria_service.validate_weighting_rules)
    if (draft.courses.length === 0) {
      flash("error", "Choose at least one course to count.");
      return;
    }
    if (pathway === "csc05" && draft.courses.length < 3) {
      flash("error", "UCT (CSC05) applicants are ranked on their best 3 courses, so choose at least 3.");
      return;
    }

    setSaving(pathway);
    setErrorMessage("");

    try {
      const existing = criteriaRows[pathway];
      let updated: CriteriaRow;

      if (existing) {
        /* Only the fields that actually changed are sent. CriteriaUpdate
         now supports true partial updates (see schemas/criteria.py), so
         there's no need to resend both thresholds every time.*/
        const body: Record<string, unknown> = {};
        if (accept !== existing.threshold_accept) body.threshold_accept = accept;
        if (reject !== existing.threshold_reject) body.threshold_reject = reject;
        if (!sameCourses(draft.courses, coursesOf(existing))) {
          body.weighting_rules = { included_courses: draft.courses };
        }

        if (Object.keys(body).length === 0) {
          flash("saved", `${pathway.toUpperCase()} - no changes to save.`);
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
            // No list = all four courses count
            weighting_rules: sameCourses(draft.courses, COURSES)
              ? null
              : { included_courses: draft.courses },
          },
        });
      }

      setCriteriaRows((current) => ({ ...current, [pathway]: updated }));
      await refreshSummary(programId, pathway);
      /* mentions recalculation explicitly. A threshold change
       genuinely re-evaluates every application on this pathway on the
       backend (criteria_service.recalculate_all_decisions) - the old
       message ("saved successfully!") didn't say that, and it matters:
       this isn't a cosmetic save, it can change real decisions.*/
      flash(
        "saved",
        `${pathway.toUpperCase()} criteria saved. Applications on this pathway have been re-evaluated.`,
        4000
      );
    } catch (err) {
      flash("error", err instanceof ApiError ? err.message : "Save failed. Please try again.", 4000);
    } finally {
      setSaving(null);
    }
  }

  function handleReset(pathway: "csc05" | "csc06") {
    const existing = criteriaRows[pathway];
    setDrafts((current) => ({
      ...current,
      [pathway]: existing
        ? {
            accept: String(existing.threshold_accept),
            reject: String(existing.threshold_reject),
            courses: coursesOf(existing),
          }
        : EMPTY_DRAFT,
    }));
    setErrorMessage("");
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
              <div className="threshold-item">
                <label>Courses counted:</label>
                <p className="threshold-value">
                  {sameCourses(coursesOf(existing), COURSES)
                    ? "All four CS courses"
                    : coursesOf(existing).join(", ")}
                  {pathway === "csc05" && " (best 3)"}
                </p>
              </div>

              {/* how many of THIS pathway's applicants actually fall
                each side of the thresholds above, as they stand now. */}
              {summary && (
                <>
                  {/* Between the reject and accept thresholds. */}
                  <div className="threshold-item">
                    <label>Borderline (committee review):</label>
                    <p className="threshold-value">
                      {summary.borderline_count} of {summary.applicants_total} applicants
                    </p>
                  </div>
                  {/* At or above the accept threshold. */}
                  <div className="threshold-item">
                    <label>Qualify to Accept:</label>
                    <p className="threshold-value">
                      {summary.accept_count} of {summary.applicants_total} applicants
                    </p>
                  </div>
                  {/* At or below the reject threshold. */}
                  <div className="threshold-item">
                    <label>Qualify to Reject:</label>
                    <p className="threshold-value">
                      {summary.reject_count} of {summary.applicants_total} applicants
                    </p>
                  </div>
                </>
              )}
            </div>
          ) : (
            /*A pathway with no criteria yet is a real, valid state
            now (e.g. a brand new programme) */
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
                  min={MIN_REJECT_THRESHOLD}
                  max={MAX_ACCEPT_THRESHOLD}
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
                  min={MIN_REJECT_THRESHOLD}
                  max={MAX_ACCEPT_THRESHOLD}
                  value={draft.reject}
                  onChange={(e) => updateDraft(pathway, "reject", e.target.value)}
                  className="form-input"
                />
              </div>

              <fieldset className="form-group course-choices">
                <legend>Courses counted toward the average:</legend>
                {COURSES.map((course) => (
                  <label key={course} className="course-choice">
                    <input
                      type="checkbox"
                      checked={draft.courses.includes(course)}
                      onChange={() => toggleCourse(pathway, course)}
                    />{" "}
                    {course}
                  </label>
                ))}
              </fieldset>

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