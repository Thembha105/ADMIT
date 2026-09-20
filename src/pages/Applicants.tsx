import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type {Role} from "../types";
import { apiFetch, ApiError } from "../api/client";



// Applicant attribute type — one row of GET /api/applicants/list/{program_id}
type Applicant = {
    id: number;
    student_number: string;      // Campus ID
    first_name: string;
    last_name: string;
    source: string | null;       // "csc05" | "csc06"
    average: number | null;      // null when there are no verified marks yet
    application_status: string | null;
    decision_status: string | null;  // stored in ASR's own words, e.g. "Firm Offer"
};

interface Program {
    id: number;
}

interface ApplicantsProps {
    role: Role;
}


// Filter options
const ACADEMICPLANS = [
    "SH001CSC05",
    "SH001CSC06"
];

// Matches the Status column (the application's status)
const STATUSES = [
    { value: "applied", label: "Applied" },
    { value: "reviewed", label: "Reviewed" },
    { value: "decision_pending", label: "Decision pending" },
];

// Matches the Decision column by how the stored ASR wording starts, so
// "Conditional Offer: Change application from CSC05 to CSC06" is found
// under "Conditional Offer".
const DECISIONS = [
    "Firm Offer",
    "Conditional Offer",
    "Deny",
    "Under Review",
];


// The academic plan as ASR writes it, e.g. "SH001CSC05"
function academicPlanOf(applicant: Applicant): string {
    return applicant.source ? `SH001${applicant.source.toUpperCase()}` : "—";
}


// "decision_pending" -> "Decision pending"
function formatStatus(value: string | null): string {
    if (!value) return "—";
    return value.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}


// Where the applicant page starts
function Applicants({ role }: ApplicantsProps) {
    //all initialised variables
    const [applicants, setApplicants] = useState<Applicant[]>([]);

    const [loading, setLoading] = useState(true);

    const [loadError, setLoadError] = useState<string | null>(null);

    const [searchApplicant, setSearchApplicant] = useState("");

    const [activeStatuses, setActiveStatuses] =
        useState<string[]>([]);

    const [academicPlan, setAcademicPlan] =
        useState("All academic plans");

    const [selectedDecision, setSelectedDecision] =
        useState("All decisions");

    const [sortDesc, setSortDesc] =
        useState(true);

    const [showFilter, setShowFilter] =
        useState(true);


    // Load the applicants from the backend
    useEffect(() => {
        let cancelled = false;

        async function load() {
            try {
                const programs = await apiFetch<Program[]>("/programs/");
                if (cancelled) return;

                if (programs.length === 0) {
                    setLoadError("No programme found. Create a programme before viewing applicants.");
                    return;
                }

                const rows = await apiFetch<Applicant[]>(`/applicants/list/${programs[0].id}`);
                if (cancelled) return;

                setApplicants(rows);
            } catch (err) {
                if (cancelled) return;
                setLoadError(
                    err instanceof ApiError
                        ? err.message
                        : "Could not load applicants. Is the backend running?"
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


    // For the status filter using a toggle button
    function toggleFilter(status: string) {

        setActiveStatuses((currentStatuses) => {

            if (currentStatuses.includes(status)) {

                return currentStatuses.filter(
                    (currentStatus) =>
                        currentStatus !== status
                );
            }

            return [...currentStatuses, status];
        });
    }


    // To clear the filters
    function clearFilters() {

        setActiveStatuses([]);

        setAcademicPlan("All academic plans");

        setSelectedDecision("All decisions");

        setSearchApplicant("");
    }


    // Shows the number of active filters
    const activeFilterCount =
        activeStatuses.length +
        (academicPlan !== "All academic plans" ? 1 : 0) +
        (selectedDecision !== "All decisions" ? 1 : 0);


    // To search, filter and sort applicants
    const results = useMemo(() => {

        return applicants

            .filter((applicant) => {

                const searchText =
                    searchApplicant.toLowerCase().trim();


                const matchesSearch =
                    searchText === "" ||

                    applicant.first_name
                        .toLowerCase()
                        .includes(searchText) ||

                    applicant.last_name
                        .toLowerCase()
                        .includes(searchText) ||

                    applicant.student_number
                        .toLowerCase()
                        .includes(searchText);


                const matchesStatus =
                    activeStatuses.length === 0 ||
                    (applicant.application_status !== null &&
                        activeStatuses.includes(applicant.application_status));


                const matchesAcademicPlan =
                    academicPlan === "All academic plans" ||
                    academicPlanOf(applicant) === academicPlan;


                const matchesDecision =
                    selectedDecision === "All decisions" ||
                    (applicant.decision_status ?? "")
                        .toLowerCase()
                        .startsWith(selectedDecision.toLowerCase());


                return (
                    matchesSearch &&
                    matchesStatus &&
                    matchesAcademicPlan &&
                    matchesDecision
                );
            })


            .sort((a, b) => {

                // Applicants without an average (no verified marks) go last
                if (a.average === null && b.average === null) return 0;
                if (a.average === null) return 1;
                if (b.average === null) return -1;

                if (sortDesc) {
                    return b.average - a.average;
                }

                return a.average - b.average;
            });

    }, [
        applicants,
        searchApplicant,
        activeStatuses,
        academicPlan,
        selectedDecision,
        sortDesc
    ]);

    const navigate = useNavigate();

    // The rest of the page and where CSS applies
    return (

        <div className="app">

            {/* Sidebar */}

            <Sidebar role={role} active="applicants" />


            {/* Main content displayed on page */}

            <main className="main">

                <div className="page-header">

                    <p className="page-subheader">
                        Honours Admissions
                    </p>


                    <h1>Applicants</h1>


                    <p className="page-subtitle">
                        {loading
                            ? "Loading applicants..."
                            : `${results.length} of ${applicants.length} applicants`}
                    </p>

                </div>


                {loadError && <div className="error-message">{loadError}</div>}


                {/* Search, Filter and Sort buttons */}

                <div className="search-bar">

                    <input
                        type="text"
                        value={searchApplicant}
                        onChange={(e) =>
                            setSearchApplicant(e.target.value)
                        }
                        placeholder="Search for applicant by name or applicant ID"
                        className="search-input"
                    />


                    {searchApplicant && (

                        <button
                            type="button"
                            className="clear-search-button"
                            onClick={() =>
                                setSearchApplicant("")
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
                        Sort Average ↕
                    </button>

                </div>


                {/* Filter section */}

                {showFilter && (

                    <div className="filter-panel">

                        {/* Status filter */}

                        <div className="filter-section">

                            <p className="filter-label">
                                Status
                            </p>


                            <div className="filter-options">

                                {STATUSES.map((state) => {

                                    const active =
                                        activeStatuses.includes(state.value);


                                    return (

                                        <button
                                            key={state.value}
                                            type="button"
                                            className={
                                                active
                                                    ? "filter-option active"
                                                    : "filter-option"
                                            }
                                            onClick={() =>
                                                toggleFilter(state.value)
                                            }
                                        >
                                            {state.label}
                                        </button>

                                    );

                                })}

                            </div>

                        </div>


                        {/* Academic plan */}

                        <div className="filter-section">

                            <p className="filter-label">
                                Academic plan
                            </p>


                            <select
                                value={academicPlan}
                                onChange={(e) =>
                                    setAcademicPlan(e.target.value)
                                }
                                className="filter-select"
                            >

                                <option>
                                    All academic plans
                                </option>


                                {ACADEMICPLANS.map(
                                    (currentAcademicPlan) => (

                                        <option
                                            key={currentAcademicPlan}
                                            value={currentAcademicPlan}
                                        >
                                            {currentAcademicPlan}
                                        </option>

                                    )
                                )}

                            </select>

                        </div>


                        {/* Decision */}

                        <div className="filter-section">

                            <p className="filter-label">
                                Decision
                            </p>


                            <select
                                value={selectedDecision}
                                onChange={(e) =>
                                    setSelectedDecision(e.target.value)
                                }
                                className="filter-select"
                            >

                                <option>
                                    All decisions
                                </option>


                                {DECISIONS.map((currentDecision) => (

                                    <option
                                        key={currentDecision}
                                        value={currentDecision}
                                    >
                                        {currentDecision}
                                    </option>

                                ))}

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


                {/* Applicant table */}

                <div className="applicant-table-container">

                    {loading ? (

                        <div className="no-results">Loading...</div>

                    ) : results.length === 0 ? (

                        <div className="no-results">

                            No applicants match your search
                            or filters.

                        </div>

                    ) : (

                        <table className="applicant-table">

                            <thead>

                                <tr>
                                    <th>
                                        CampusID
                                    </th>

                                    <th>
                                        Name
                                    </th>

                                    <th>
                                        Surname
                                    </th>

                                    <th>
                                        Programme
                                    </th>

                                    <th>
                                        Average
                                    </th>

                                    <th>
                                        Status
                                    </th>

                                    <th>
                                        Decision
                                    </th>

                                </tr>

                            </thead>


                            <tbody>

                                {results.map((applicant) => (

                                    <tr
                                        key={applicant.id}
                                        onClick={() => navigate(`/applicants/${applicant.student_number}`)}
                                        className="applicant-row"

                                    >

                                        <td>
                                            <p className="applicant-id">

                                                {applicant.student_number}

                                            </p>
                                        </td>

                                        <td>

                                            <div className="applicant-name">


                                                    <p className="applicant-full-name">

                                                        {applicant.first_name}
                                                    </p>


                                            </div>

                                        </td>

                                        <td>
                                             <div className="applicant-name">
                                                <p   className="applicant-full-name">
                                                    {applicant.last_name}
                                                </p>
                                            </div>
                                        </td>

                                         <td>
                                            {academicPlanOf(applicant)}
                                        </td>


                                        <td>
                                            {applicant.average !== null ? `${applicant.average}%` : "—"}
                                        </td>


                                        <td>
                                            {formatStatus(applicant.application_status)}
                                        </td>


                                        <td>

                                            {applicant.decision_status ?? "—"}

                                        </td>

                                    </tr>

                                ))}

                            </tbody>

                        </table>

                    )}

                </div>

            </main>

        </div>

    );
}


export default Applicants;
