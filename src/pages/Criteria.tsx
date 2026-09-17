import { useEffect, useState } from "react";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { canEditCriteria, canViewCriteria } from "../types";
// ADDED: the shared API client — this page used to be 100% local state with
// nothing wired to the backend.
import { apiFetch, ApiError } from "../api/client";

type ProgramCriteria = {
    acceptThreshold: number;
    rejectThreshold: number;
};

interface CriteriaProps {
    role: Role;
}

// Starting numbers shown before the real criteria has loaded (or if nothing
// has been saved for this program yet) — same values the page always used.
const DEFAULT_CRITERIA = {
    CSC05: {
        acceptThreshold: 82,
        rejectThreshold: 70
    },
    CSC06: {
        acceptThreshold: 75,
        rejectThreshold: 65
    }
};

// ADDED: shape of GET /api/programs/ — only the id is needed, to know which
// program's criteria to load/save (the system currently has one program).
interface Program {
    id: number;
}

// ADDED: matches schemas/criteria.py's CriteriaResponse.
interface CriteriaResponse {
    id: number;
    program_id: number;
    threshold_accept: number;
    threshold_reject: number;
    weighting_rules: Record<string, unknown> | null;
}

// ADDED: matches GET /api/criteria/{program_id}/qualification-summary —
// how many of a pathway's applicants qualify for accept/borderline/reject
// against the criteria threshold that's actually saved right now.
interface QualificationSummary {
    applicants_total: number;
    accept_count: number;
    borderline_count: number;
    reject_count: number;
    not_yet_ranked_count: number;
}

function Criteria({ role }: CriteriaProps) {
    const isEditor = canEditCriteria(role);
    const isViewer = canViewCriteria(role);

    const [criteria, setCriteria] = useState(DEFAULT_CRITERIA);
    const [totalSpaces, setTotalSpaces] = useState(100);
    
    const [csc05AcceptThreshold, setCsc05AcceptThreshold] = useState(
        DEFAULT_CRITERIA.CSC05.acceptThreshold
    );
    const [csc05RejectThreshold, setCsc05RejectThreshold] = useState(
        DEFAULT_CRITERIA.CSC05.rejectThreshold
    );

    const [csc06AcceptThreshold, setCsc06AcceptThreshold] = useState(
        DEFAULT_CRITERIA.CSC06.acceptThreshold
    );
    const [csc06RejectThreshold, setCsc06RejectThreshold] = useState(
        DEFAULT_CRITERIA.CSC06.rejectThreshold
    );

    const [saveMessage, setSaveMessage] = useState("");
    const [errorMessage, setErrorMessage] = useState("");

    const csc05Spaces = Math.round(totalSpaces * 0.8);
    const csc06Spaces = totalSpaces - csc05Spaces;

    // ADDED: the real program + saved criteria this page is actually reading
    // from and writing to, plus each pathway's qualifying-applicant counts.
    // NOTE: the database has one Criteria row per program (not one per
    // pathway) — CSC05 and CSC06 share the same accept/reject thresholds.
    // Saving from either card updates that same shared row; each card's
    // qualifying counts are still worked out separately, scoped to that
    // pathway's own applicants.
    const [programId, setProgramId] = useState<number | null>(null);
    const [savedCriteria, setSavedCriteria] = useState<CriteriaResponse | null>(null);
    const [summaryCsc05, setSummaryCsc05] = useState<QualificationSummary | null>(null);
    const [summaryCsc06, setSummaryCsc06] = useState<QualificationSummary | null>(null);

    // ADDED: load the real program, its saved criteria (if any), and each
    // pathway's qualifying-applicant counts on mount.
    useEffect(() => {
        let cancelled = false;

        async function load() {
            try {
                const programs = await apiFetch<Program[]>("/programs/");
                if (cancelled || programs.length === 0) return;

                const id = programs[0].id;
                setProgramId(id);

                try {
                    const fetchedCriteria = await apiFetch<CriteriaResponse>(`/criteria/${id}`);
                    if (cancelled) return;
                    setSavedCriteria(fetchedCriteria);
                    setCriteria({
                        CSC05: {
                            acceptThreshold: fetchedCriteria.threshold_accept,
                            rejectThreshold: fetchedCriteria.threshold_reject,
                        },
                        CSC06: {
                            acceptThreshold: fetchedCriteria.threshold_accept,
                            rejectThreshold: fetchedCriteria.threshold_reject,
                        },
                    });
                    setCsc05AcceptThreshold(fetchedCriteria.threshold_accept);
                    setCsc05RejectThreshold(fetchedCriteria.threshold_reject);
                    setCsc06AcceptThreshold(fetchedCriteria.threshold_accept);
                    setCsc06RejectThreshold(fetchedCriteria.threshold_reject);

                    const [csc05Summary, csc06Summary] = await Promise.all([
                        apiFetch<QualificationSummary>(`/criteria/${id}/qualification-summary?pathway=csc05`),
                        apiFetch<QualificationSummary>(`/criteria/${id}/qualification-summary?pathway=csc06`),
                    ]);
                    if (cancelled) return;
                    setSummaryCsc05(csc05Summary);
                    setSummaryCsc06(csc06Summary);
                } catch (err) {
                    // No criteria saved for this program yet — the page just
                    // keeps showing the starting DEFAULT_CRITERIA values
                    // above, ready for a convener to Save for the first time.
                    if (!(err instanceof ApiError && err.status === 404)) {
                        throw err;
                    }
                }
            } catch (err) {
                if (cancelled) return;
                setErrorMessage(
                    err instanceof ApiError
                        ? err.message
                        : "Could not load criteria. Is the backend running?"
                );
                setTimeout(() => setErrorMessage(""), 3000);
            }
        }

        load();
        return () => {
            cancelled = true;
        };
    }, []);

    // CHANGED: now saves to the real backend (POST if this program has no
    // criteria yet, PATCH if it does), then refreshes both pathways'
    // qualifying counts against the newly saved threshold.
    async function handleSaveCriteria(program: "CSC05" | "CSC06") {
        if (!isEditor) {
            setErrorMessage("You don't have permission to edit criteria.");
            setTimeout(() => setErrorMessage(""), 3000);
            return;
        }

        const acceptValue = program === "CSC05" ? csc05AcceptThreshold : csc06AcceptThreshold;
        const rejectValue = program === "CSC05" ? csc05RejectThreshold : csc06RejectThreshold;

        if (acceptValue <= rejectValue) {
            setErrorMessage("Accept threshold must be greater than reject threshold!");
            setTimeout(() => setErrorMessage(""), 3000);
            return;
        }

        if (programId === null) {
            setErrorMessage("No programme found to save criteria against.");
            setTimeout(() => setErrorMessage(""), 3000);
            return;
        }

        const body = {
            program_id: programId,
            threshold_accept: acceptValue,
            threshold_reject: rejectValue,
            weighting_rules: savedCriteria?.weighting_rules ?? null,
        };

        try {
            const saved = savedCriteria
                ? await apiFetch<CriteriaResponse>(`/criteria/${programId}`, {
                      method: "PATCH",
                      body,
                  })
                : await apiFetch<CriteriaResponse>("/criteria/", {
                      method: "POST",
                      body,
                  });

            setSavedCriteria(saved);
            // Thresholds are shared program-wide, so both cards reflect
            // whichever one was just saved.
            setCriteria({
                CSC05: { acceptThreshold: saved.threshold_accept, rejectThreshold: saved.threshold_reject },
                CSC06: { acceptThreshold: saved.threshold_accept, rejectThreshold: saved.threshold_reject },
            });
            setCsc05AcceptThreshold(saved.threshold_accept);
            setCsc05RejectThreshold(saved.threshold_reject);
            setCsc06AcceptThreshold(saved.threshold_accept);
            setCsc06RejectThreshold(saved.threshold_reject);

            const [csc05Summary, csc06Summary] = await Promise.all([
                apiFetch<QualificationSummary>(`/criteria/${programId}/qualification-summary?pathway=csc05`),
                apiFetch<QualificationSummary>(`/criteria/${programId}/qualification-summary?pathway=csc06`),
            ]);
            setSummaryCsc05(csc05Summary);
            setSummaryCsc06(csc06Summary);

            setSaveMessage(`${program} criteria saved successfully!`);
            setErrorMessage("");
            setTimeout(() => setSaveMessage(""), 3000);
        } catch (err) {
            setErrorMessage(
                err instanceof ApiError ? err.message : "Could not save criteria."
            );
            setTimeout(() => setErrorMessage(""), 3000);
        }
    }

    // CHANGED: resets the edit fields back to the last SAVED threshold (not
    // a hardcoded default) once something real has been saved; falls back to
    // the original DEFAULT_CRITERIA numbers if nothing has been saved yet.
    function handleReset(program: "CSC05" | "CSC06") {
        if (!isEditor) {
            setErrorMessage("You don't have permission to edit criteria.");
            setTimeout(() => setErrorMessage(""), 3000);
            return;
        }

        const fallback = savedCriteria
            ? { acceptThreshold: savedCriteria.threshold_accept, rejectThreshold: savedCriteria.threshold_reject }
            : DEFAULT_CRITERIA[program];

        if (program === "CSC05") {
            setCsc05AcceptThreshold(fallback.acceptThreshold);
            setCsc05RejectThreshold(fallback.rejectThreshold);
        } else {
            setCsc06AcceptThreshold(fallback.acceptThreshold);
            setCsc06RejectThreshold(fallback.rejectThreshold);
        }
        setSaveMessage("");
        setErrorMessage("");
    }

    // If user can't view, show permission denied
    if (!isViewer) {
        return (
            <div className="app">
                <Sidebar role={role} active="criteria" />
                <main className="Main">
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

    // Render a single program criteria section
    const renderProgramCriteria = (program: "CSC05" | "CSC06", title: string) => {
        // ADDED: this pathway's qualifying-applicant counts, if loaded.
        const summary = program === "CSC05" ? summaryCsc05 : summaryCsc06;

        return (
        <div className="program-criteria-card">
            <h2>{title}</h2>

            {/* Current Criteria Section - visible to all */}
            <div className="criteria-section-current">
                <h3>Current Criteria</h3>
                <div className="threshold-info">
                    <div className="threshold-item">
                        <label>Accept Threshold:</label>
                        <p className="threshold-value">
                            {criteria[program].acceptThreshold}%
                        </p>
                    </div>
                    <div className="threshold-item">
                        <label>Reject Threshold:</label>
                        <p className="threshold-value">
                            {criteria[program].rejectThreshold}%
                        </p>
                    </div>

                    {/* ADDED: how many of THIS pathway's applicants actually
                        qualify for the range set above, right now. */}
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
            </div>

            {/* Edit Criteria Section - only for editors */}
            {isEditor && (
                <div className="criteria-section-edit">
                    <h3>Edit Criteria</h3>
                    <div className="edit-form">
                        <div className="form-group">
                            <label htmlFor={`${program.toLowerCase()}-accept-threshold`}>
                                Accept Threshold (%):
                            </label>
                            <input
                                id={`${program.toLowerCase()}-accept-threshold`}
                                type="number"
                                min="0"
                                max="100"
                                value={program === "CSC05" ? csc05AcceptThreshold : csc06AcceptThreshold}
                                onChange={(e) => {
                                    const newValue = Number(e.target.value);
                                    program === "CSC05" 
                                        ? setCsc05AcceptThreshold(newValue)
                                        : setCsc06AcceptThreshold(newValue);
                                }}
                                className="form-input"
                            />
                        </div>

                        <div className="form-group">
                            <label htmlFor={`${program.toLowerCase()}-reject-threshold`}>
                                Reject Threshold (%):
                            </label>
                            <input
                                id={`${program.toLowerCase()}-reject-threshold`}
                                type="number"
                                min="0"
                                max="100"
                                value={program === "CSC05" ? csc05RejectThreshold : csc06RejectThreshold}
                                onChange={(e) => {
                                    const newValue = Number(e.target.value);
                                    program === "CSC05" 
                                        ? setCsc05RejectThreshold(newValue)
                                        : setCsc06RejectThreshold(newValue);
                                }}
                                className="form-input"
                            />
                        </div>

                        <div className="form-buttons">
                            <button
                                type="button"
                                className="btn-save"
                                onClick={() => handleSaveCriteria(program)}
                            >
                                Save {program} Criteria
                            </button>
                            <button
                                type="button"
                                className="btn-reset"
                                onClick={() => handleReset(program)}
                            >
                                Reset
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </div>
        );
    };

    // Main render
    return (
        <div className="app">
            <Sidebar role={role} active="criteria" />
            <main className="Main">
                <div className="page-header">
                    <p className="page-subheader">Honours Admissions</p>
                    <h1>Admissions Criteria</h1>
                </div>

                {/* Status messages */}
                {saveMessage && <div className="success-message">{saveMessage}</div>}
                {errorMessage && <div className="error-message">{errorMessage}</div>}

                {/* Criteria sections */}
                <div className="criteria-container-programs">
                    {renderProgramCriteria("CSC05", "CS05 - Internal Students")}
                    {renderProgramCriteria("CSC06", "CS06 - External Students")}
                </div>
            </main>
        </div>
    );
}

export default Criteria;
