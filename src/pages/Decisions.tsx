import { useMemo, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import "../index.css";

// Decision type
type Decision = {
    campusID: string;
    applicant: string;
    programme: string;
    decision: string;
};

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

function Decisions() {
    const [searchDecision, setSearchDecision] = useState("");
    const [activeDecisions, setActiveDecisions] = useState<string[]>([]);
    const [programme, setProgramme] = useState("All programmes");
    const [sortDesc, setSortDesc] = useState(true);
    const [showFilter, setShowFilter] = useState(true);
    const [showExport, setShowExport] = useState(false);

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

    const navigate = useNavigate();

    return (
        <div className="app">
            {/* Sidebar section */}
            <aside className="sidebar">
                <h2>ADMIT</h2>

                <NavLink to="/dashboard" className="sidebar-item">
                    Dashboard
                </NavLink>

                <NavLink to="/applicants" className="sidebar-item">
                    Applicants
                </NavLink>

                <NavLink to="/asr-import" className="sidebar-item">
                    ASR Import
                </NavLink>

                <NavLink to="/criteria" className="sidebar-item">
                    Criteria
                </NavLink>

                <NavLink to="/decisions" className="sidebar-item active">
                    Decisions
                </NavLink>

                <NavLink to="/" className="sidebar-item">
                    Logout
                </NavLink>
            </aside>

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

                        {/* Export button */}
                        <div className="export-button-container">
                            <button
                                type="button"
                                className="btn-primary"
                                onClick={() => setShowExport(true)}
                            >
                                Generate Decision Export
                            </button>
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
                                <p className="export-count">
                                    {results.length} updated decisions found.
                                </p>

                                <div className="export-file">
                                    <p className="export-filename">
                                        📄 Decisions-2026-08-30.xlsx
                                    </p>
                                </div>

                                <button
                                    type="button"
                                    className="btn-primary"
                                    onClick={() =>
                                        alert("Downloading Decisions-2026-08-30.xlsx")
                                    }
                                >
                                    Download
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