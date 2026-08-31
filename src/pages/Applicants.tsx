import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type {Role} from "../types";



// Applicant attribute type
type Applicant = {
    campusID: string;
    name: string;
    surname: string;
    academicPlan: string;
    avg: number;
    state: string;
    decision: string;
    applicationStatus: string;
};

interface ApplicantsProps {
    role: Role;
}

// Dummy data where API will replace with real data
const APPLICANTS: Applicant[] = [
    {
        campusID: "MLKRAN020",
        name: "Ranjeet",
        surname: "Ndlovu",
        academicPlan: "SH001CSC05",
        avg: 78,
        state: "Under review",
        decision: "Unknown",
        applicationStatus: "2026-06-12"
    },

    {
        campusID: "GMDAYA001",
        name: "Ayanda",
        surname: "Gumede",
        academicPlan: "SH001CSC05",
        avg: 90,
        state: "Reviewed",
        decision: "Accepted",
        applicationStatus: "2026-06-12"
    },

    {
        campusID: "MHLPOR003",
        name: "Portia",
        surname: "Mahalaba",
        academicPlan: "SH001CSC06",
        avg: 78,
        state: "Reviewed",
        decision: "Rejected",
        applicationStatus: "2026-06-12"
    }
];


// Filter options
const ACADEMICPLANS = [
    "SH001CSC05",
    "SH001CSC06"
];

const STATUSES = [
    "Accepted",
    "Rejected",
    "Under review"
];


// Where the applicant page starts
function Applicants({ role }: ApplicantsProps) {
    //all initialised variables
    const [searchApplicant, setSearchApplicant] = useState("");

    const [activeStatuses, setActiveStatuses] =
        useState<string[]>([]);

    const [academicPlan, setAcademicPlan] =
        useState("All academic plans");

    const [sortDesc, setSortDesc] =
        useState(true);

    const [showFilter, setShowFilter] =
        useState(true);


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

        setSearchApplicant("");
    }


    // Shows the number of active filters
    const activeFilterCount =
        activeStatuses.length +
        (academicPlan !== "All academic plans" ? 1 : 0);


    // To search, filter and sort applicants
    const results = useMemo(() => {

        return APPLICANTS

            .filter((applicant) => {

                const searchText =
                    searchApplicant.toLowerCase().trim();


                const matchesSearch =
                    searchText === "" ||

                    applicant.name
                        .toLowerCase()
                        .includes(searchText) ||

                    applicant.surname
                        .toLowerCase()
                        .includes(searchText) ||

                    applicant.campusID
                        .toLowerCase()
                        .includes(searchText);


                const matchesStatus =
                    activeStatuses.length === 0 ||
                    activeStatuses.includes(
                        applicant.state
                    );


                const matchesAcademicPlan =
                    academicPlan === "All academic plans" ||
                    applicant.academicPlan === academicPlan;


                return (
                    matchesSearch &&
                    matchesStatus &&
                    matchesAcademicPlan
                );
            })


            .sort((a, b) => {

                if (sortDesc) {
                    return b.avg - a.avg;
                }

                return a.avg - b.avg;
            });

    }, [
        searchApplicant,
        activeStatuses,
        academicPlan,
        sortDesc
    ]);

    const navigate = useNavigate();

    // The rest of the page and where CSS applies
    return (

        <div className="app">

            {/* Sidebar */}

<<<<<<< HEAD
            <aside className="sidebar">

                <h2>ADMIT</h2>


               <NavLink to="/dashboard" className="sidebar-item">
                    Dashboard
                </NavLink>

                <NavLink to="/applicants" className="sidebar-item active">
                    Applicants
                </NavLink>

                <NavLink to="/asr-import" className="sidebar-item">
                    ASR Import
                </NavLink>
                
                <NavLink to="/criteria" className="sidebar-item">
                    Criteria
                </NavLink>

                <NavLink to="/decisions" className="sidebar-item">
                    Decisions
                </NavLink>

                <NavLink to="/" className="sidebar-item">
                    Logout
                </NavLink>



            </aside>
=======
            <Sidebar role={role} active="applicants" />
>>>>>>> 12f0298 (updated role-based access)


            {/* Main content displayed on page */}

            <main className="Main">

                <div className="page-header">

                    <p className="page-subheader">
                        Honours Admissions
                    </p>


                    <h1>Applicants</h1>


                    <p className="page-subtitle">
                        {results.length} of {APPLICANTS.length} applicants
                    </p>

                </div>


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
                                        activeStatuses.includes(state);


                                    return (

                                        <button
                                            key={state}
                                            type="button"
                                            className={
                                                active
                                                    ? "filter-option active"
                                                    : "filter-option"
                                            }
                                            onClick={() =>
                                                toggleFilter(state)
                                            }
                                        >
                                            {state}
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

                    {results.length === 0 ? (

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
                                        key={applicant.campusID}
                                        onClick={() => navigate(`/applicants/${applicant.campusID}`)}
                                        className="applicant-row"
                                    
                                    >

                                        <td>
                                            <p className="applicant-id">

                                                {applicant.campusID}

                                            </p>
                                        </td>
                                        
                                        <td>

                                            <div className="applicant-name">


                                                    <p className="applicant-full-name">

                                                        {applicant.name}
                                                    </p>


                                            </div>

                                        </td>

                                        <td>
                                             <div className="applicant-name">
                                                <p   className="applicant-full-name">
                                                    {applicant.surname}
                                                </p> 
                                            </div>
                                        </td>
                                           
                                         <td>
                                            {applicant.academicPlan}
                                        </td>


                                        <td>
                                            {applicant.avg}%
                                        </td>


                                        <td>
                                            {applicant.state}
                                        </td>


                                        <td>

                                            {applicant.decision}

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