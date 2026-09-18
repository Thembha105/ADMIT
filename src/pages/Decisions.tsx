import { useEffect, useMemo, useState } from "react";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
// ADDED: the shared API client — needed to make the export/download buttons
// below actually call the backend instead of just alert()-ing.
import { apiDownload, apiFetch, ApiError } from "../api/client";

// ADDED: shape of GET /programs/, matching Applicants.tsx's Program type —
// only field needed here is the id, to know which program to export.
interface Program {
  id: number;
}

// ADDED: shape of the JSON POST /api/decisions/export/{program_id} returns.
interface ExportResult {
  exported_count: number;
  file_path: string;
  message: string;
}

// Decision type
type Decision = {
    campusID: string;
    applicant: string;
    programme: string;
    decision: string;
};

interface DecisionsProps {
    role: Role;
}

// Dummy data where API will replace with real data
const DECISIONS: Decision[] = [

    {
        campusID: "GMDAYA001",
        applicant: "Ayanda Gumede",
        programme: "CSC05",
        decision: "Accepted",
    },
    
    {
        campusID: "MLKRAN020",
        applicant: "Ranjeet Ndlovu",
        programme: "CSC05",
        decision: "Under Review"
    },
    
    {
        campusID: "MHLPOR003",
        applicant: "Portia Mahalaba",
        programme: "CSC06",
        decision: "Rejected",
    },
    
    {
        campusID: "JANSMI201",
        applicant: "Jane Smith",
        programme: "CSC06",
        decision: "Firm Offer"
    },
    {
        campusID: "JONADS001",
        applicant: "John Adams",
        programme: "CSC05",
        decision: "Conditional Offer"
    },
    
];

// Filter options
const DECISION_STATUSES = [
    "Firm Offer",
    "Conditional Offer",
    "Deny: Not competitive",
    "Deny: requirements not met"
];

const PROGRAMMES = [
    "CSC05",
    "CSC06"
];

function Decisions({ role }: DecisionsProps) {
    
    // Only admin can export decisions
    const canExport = role === "admin";
    
    const [searchDecision, setSearchDecision] = useState("");
    const [activeDecisions, setActiveDecisions] = useState<string[]>([]);
    const [programme, setProgramme] = useState("All programmes");
    const [sortDesc, setSortDesc] = useState(true);
    const [showFilter, setShowFilter] = useState(true);
    const [showExport, setShowExport] = useState(false);

    // ADDED: real program id (needed to call the export/download endpoints),
    // and the real export result/error/loading state for the export flow —
    // the table above stays on its existing mock data, only the export
    // button and the download button now talk to the backend.
    const [programId, setProgramId] = useState<number | null>(null);
    const [exportResult, setExportResult] = useState<ExportResult | null>(null);
    const [exportError, setExportError] = useState("");
    const [exporting, setExporting] = useState(false);
    const [downloading, setDownloading] = useState(false);

    // ADDED: fetch the programme id on mount, same approach Applicants.tsx
    // uses — the export endpoints are scoped per programme.
    useEffect(() => {
        let cancelled = false;

        async function loadProgram() {
            try {
                const programs = await apiFetch<Program[]>("/programs/");
                if (cancelled) return;
                if (programs.length > 0) {
                    setProgramId(programs[0].id);
                }
            } catch {
                // Export simply stays unavailable (handleExport below checks
                // programId) — the mock table above doesn't depend on this.
            }
        }

        loadProgram();
        return () => {
            cancelled = true;
        };
    }, []);

    // Toggle decision filter
    function toggleFilter(status: string) {
        setActiveDecisions((currentDecisions) => {
            if (currentDecisions.includes(status)) {
                return currentDecisions.filter(
                    (currentStatus) => currentStatus !== status
                );
            }
            return [...currentDecisions, status];
        });
    }

    // Clear filters
    function clearFilters() {
        setActiveDecisions([]);
        setProgramme("All programmes");
        setSearchDecision("");
    }

    // Active filter count
    const activeFilterCount =
        activeDecisions.length +
        (programme !== "All programmes" ? 1 : 0);

    // Search, filter and sort decisions
    const results = useMemo(() => {
        return DECISIONS
            .filter((decision) => {
                const searchText = searchDecision.toLowerCase().trim();

                const matchesSearch =
                    searchText === "" ||
                    decision.applicant.toLowerCase().includes(searchText) ||
                    decision.campusID.toLowerCase().includes(searchText);

                const matchesDecision =
                    activeDecisions.length === 0 ||
                    activeDecisions.includes(decision.decision);

                const matchesProgramme =
                    programme === "All programmes" ||
                    decision.programme === programme;

                return (
                    matchesSearch &&
                    matchesDecision &&
                    matchesProgramme
                );
            })
            .sort((a, b) => {
                const aOrder = DECISION_STATUSES.indexOf(a.decision);
                const bOrder = DECISION_STATUSES.indexOf(b.decision);
                
                if (sortDesc) {
                    return bOrder - aOrder;
                }
                return aOrder - bOrder;
            });
    }, [
        searchDecision,
        activeDecisions,
        programme,
        sortDesc
    ]);

    // CHANGED: handleExport now actually calls the backend export endpoint
    // (POST /api/decisions/export/{program_id}) instead of just flipping to
    // the export view with no real data behind it.
    async function handleExport() {
        if (!canExport) {
            alert("You don't have permission to export decisions.");
            return;
        }
        if (programId === null) {
            setExportError("No programme found to export.");
            return;
        }

        setExporting(true);
        setExportError("");
        try {
            const result = await apiFetch<ExportResult>(
                `/decisions/export/${programId}`,
                { method: "POST" }
            );
            setExportResult(result);
            setShowExport(true);
        } catch (err) {
            setExportError(
                err instanceof ApiError
                    ? err.message
                    : "Could not export decisions. Is the backend running?"
            );
        } finally {
            setExporting(false);
        }
    }

    // ADDED: handleDownload calls the real download endpoint (GET
    // /api/decisions/export/{program_id}/download), gets the actual .xlsx
    // bytes back, and triggers a real browser file save — replacing the old
    // `alert("Downloading ...")` placeholder. The backend serves the file the
    // export above already wrote, so this is a straight file transfer rather
    // than a second full rebuild of the same workbook.
    async function handleDownload() {
        if (programId === null) return;

        setDownloading(true);
        try {
            const { blob, filename } = await apiDownload(
                `/decisions/export/${programId}/download`
            );
            const url = window.URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = url;
            link.download = filename;
            document.body.appendChild(link);
            link.click();
            link.remove();
            window.URL.revokeObjectURL(url);
        } catch (err) {
            alert(
                err instanceof ApiError
                    ? err.message
                    : "Could not download the export file."
            );
        } finally {
            setDownloading(false);
        }
    }

    return (
        <div className="app">
            {/* Sidebar section */}
            <Sidebar role={role} active="decisions" />

            {/* Main content */}
            <main className="Main">
                {!showExport ? (
                    <>
                        {/* Page header */}
                        <div className="page-header">
                            <p className="page-subheader">
                                Honours Admissions
                            </p>

                            <h1>Decisions</h1>

                            <p className="page-subtitle">
                                {results.length} of {DECISIONS.length} decisions
                            </p>
                        </div>

                        {/* Search, Filter and Sort buttons */}
                        <div className="search-bar">
                            <input
                                type="text"
                                value={searchDecision}
                                onChange={(e) =>
                                    setSearchDecision(e.target.value)
                                }
                                placeholder="Search by applicant name or Campus ID"
                                className="search-input"
                            />

                            {searchDecision && (
                                <button
                                    type="button"
                                    className="clear-search-button"
                                    onClick={() =>
                                        setSearchDecision("")
                                    }
                                >
                                    x
                                </button>
                            )}

                            <button
                                type="button"
                                className="filter-button"
                                onClick={() =>
                                    setShowFilter(
                                        (current) => !current
                                    )
                                }
                            >
                                Filters

                                {activeFilterCount > 0 && (
                                    <span className="filter-count">
                                        {activeFilterCount}
                                    </span>
                                )}
                            </button>

                            <button
                                type="button"
                                className="sort-button"
                                onClick={() =>
                                    setSortDesc(
                                        (current) => !current
                                    )
                                }
                            >
                                Sort Decision ↕
                            </button>
                        </div>

                        {/* Filter section */}
                        {showFilter && (
                            <div className="filter-panel">
                                {/* Decision status filter */}
                                <div className="filter-section">
                                    <p className="filter-label">
                                        Decision Status
                                    </p>

                                    <div className="filter-options">
                                        {DECISION_STATUSES.map((status) => {
                                            const active =
                                                activeDecisions.includes(status);

                                            return (
                                                <button
                                                    key={status}
                                                    type="button"
                                                    className={
                                                        active
                                                            ? "filter-option active"
                                                            : "filter-option"
                                                    }
                                                    onClick={() =>
                                                        toggleFilter(status)
                                                    }
                                                >
                                                    {status}
                                                </button>
                                            );
                                        })}
                                    </div>
                                </div>

                                {/* Programme filter */}
                                <div className="filter-section">
                                    <p className="filter-label">
                                        Programme
                                    </p>

                                    <select
                                        value={programme}
                                        onChange={(e) =>
                                            setProgramme(e.target.value)
                                        }
                                        className="filter-select"
                                    >
                                        <option>
                                            All programmes
                                        </option>

                                        {PROGRAMMES.map(
                                            (currentProgramme) => (
                                                <option
                                                    key={currentProgramme}
                                                    value={currentProgramme}
                                                >
                                                    {currentProgramme}
                                                </option>
                                            )
                                        )}
                                    </select>
                                </div>

                                {/* Clear filters */}
                                {activeFilterCount > 0 && (
                                    <button
                                        type="button"
                                        className="clear-filters-button"
                                        onClick={clearFilters}
                                    >
                                        Clear all filters
                                    </button>
                                )}
                            </div>
                        )}

                        {/* Decisions table */}
                        <div className="applicant-table-container">
                            {results.length === 0 ? (
                                <div className="no-results">
                                    No decisions match your search or filters.
                                </div>
                            ) : (
                                <table className="applicant-table">
                                    <thead>
                                        <tr>
                                            <th>Campus ID</th>
                                            <th>Applicant</th>
                                            <th>Programme</th>
                                            <th>Decision</th>
                                        </tr>
                                    </thead>

                                    <tbody>
                                        {results.map((decision) => (
                                            <tr
                                                key={decision.campusID}
                                                className="applicant-row"
                                            >
                                                <td>
                                                    <p className="applicant-id">
                                                        {decision.campusID}
                                                    </p>
                                                </td>

                                                <td>
                                                    <div className="applicant-name">
                                                        <p className="applicant-full-name">
                                                            {decision.applicant}
                                                        </p>
                                                    </div>
                                                </td>

                                                <td>
                                                    {decision.programme}
                                                </td>

                                                <td>
                                                    <span className={`decision-badge ${decision.decision.includes("Deny") ? "deny" : decision.decision.includes("Conditional") ? "conditional" : "accept"}`}>
                                                        {decision.decision}
                                                    </span>
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            )}
                        </div>

                        {/* Export button - only show for admin */}
                        <div className="export-button-container">
                            {canExport ? (
                                <>
                                    <button
                                        type="button"
                                        className="btn-primary"
                                        onClick={handleExport}
                                        disabled={exporting}
                                    >
                                        {exporting
                                            ? "Generating export..."
                                            : "Generate Decision Export"}
                                    </button>
                                    {/* ADDED: real error surface for a failed export call */}
                                    {exportError && (
                                        <p className="error-message">{exportError}</p>
                                    )}
                                </>
                            ) : (
                                <p className="permission-info">
                                    Only admin can export decisions.
                                </p>
                            )}
                        </div>
                    </>
                ) : (
                    <>
                        {/* Export results view */}
                        <div className="page-header">
                            <p className="page-subheader">
                                Honours Admissions
                            </p>

                            <h1>Decision Export</h1>
                        </div>

                        <div className="export-results-container">
                            <div className="export-results">
                                {/* CHANGED: real exported_count from the backend, not
                                    the mock table's filtered length. */}
                                <p className="export-count">
                                    {exportResult?.exported_count ?? 0} decisions exported.
                                </p>

                                <div className="export-file">
                                    <p className="export-filename">
                                        📄 Decisions-{new Date().toISOString().split('T')[0]}.xlsx
                                    </p>
                                </div>

                                {/* CHANGED: now downloads the real .xlsx file from the
                                    backend instead of just alert()-ing. */}
                                <button
                                    type="button"
                                    className="btn-primary"
                                    onClick={handleDownload}
                                    disabled={downloading}
                                >
                                    {downloading ? "Downloading..." : "Download"}
                                </button>
                            </div>

                            <button
                                type="button"
                                className="btn-secondary"
                                onClick={() => setShowExport(false)}
                            >
                                Back to Decisions
                            </button>
                        </div>
                    </>
                )}
            </main>
        </div>
    );
}

export default Decisions;
