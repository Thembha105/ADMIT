import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
// ADDED: the shared API client, same one ASRImport and Login already use.
import { apiFetch, ApiError } from "../api/client";

// CHANGED: this type replaces the old mock `Applicant` type entirely.
// The old one used field names that don't exist anywhere on the backend
// (campusID, name, surname, avg, state, decision, applicationStatus) — it
// was written against imagined data, not the real schema. These fields match
// GET /api/applicants/list/{program_id} exactly.
//
// Note the shape spans four backend tables: Applicant (identity/pathway),
// Application (status), AdmissionDecision (decision_status), and a computed
// average from verified Marks. That's why a dedicated composite endpoint
// exists rather than reusing GET /api/applicants/, which returns identity only.
interface ApplicantRow {
  id: number;
  student_number: string;
  first_name: string;
  last_name: string;
  source: string | null;          // "csc05" | "csc06" — the pathway, not a programme
  institution: string | null;     // external (CSC06) applicants only
  application_id: number | null;
  application_status: string | null;   // "applied" | "reviewed" | "decision_pending"
  decision_status: string | null;      // null until a decision is recorded
  average: number | null;              // null when no VERIFIED marks exist yet
  marks_count: number;
}

interface Program {
  id: number;
  name: string;
  code: string;
}

interface ApplicantsProps {
  role: Role;
}

// CHANGED: filter options now use the backend's real enum values as keys,
// with display labels separate. The old version filtered on invented strings
// ("Under review", "SH001CSC05") that the backend never produces.
const APPLICATION_STATUSES = [
  { value: "applied", label: "Applied" },
  { value: "reviewed", label: "Reviewed" },
  { value: "decision_pending", label: "Decision pending" },
];

const PATHWAYS = [
  { value: "csc05", label: "CSC05 (Internal)" },
  { value: "csc06", label: "CSC06 (External)" },
];

function Applicants({ role }: ApplicantsProps) {
  // ADDED: real data state, replacing the hardcoded APPLICANTS array.
  const [applicants, setApplicants] = useState<ApplicantRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // ADDED: the list endpoint is scoped per programme, so the page has to
  // know which one. Same approach ASRImport uses — fetch the real list and
  // default to the first, rather than hardcoding program_id = 1.
  const [programId, setProgramId] = useState<number | null>(null);

  const [searchApplicant, setSearchApplicant] = useState("");
  const [activeStatuses, setActiveStatuses] = useState<string[]>([]);
  const [pathway, setPathway] = useState("All pathways");
  const [sortDesc, setSortDesc] = useState(true);
  const [showFilter, setShowFilter] = useState(true);

  const navigate = useNavigate();

  // ADDED: fetch the programme list on mount, then the applicants for it.
  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const programs = await apiFetch<Program[]>("/programs/");
        if (cancelled) return;

        if (programs.length === 0) {
          setLoadError("No programme found. Create a programme before viewing applicants.");
          setLoading(false);
          return;
        }

        const firstProgramId = programs[0].id;
        setProgramId(firstProgramId);

        const rows = await apiFetch<ApplicantRow[]>(`/applicants/list/${firstProgramId}`);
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
    // Guards against setting state after the component unmounts (e.g. the
    // user navigates away mid-request).
    return () => {
      cancelled = true;
    };
  }, []);

  function toggleFilter(status: string) {
    setActiveStatuses((currentStatuses) => {
      if (currentStatuses.includes(status)) {
        return currentStatuses.filter((s) => s !== status);
      }
      return [...currentStatuses, status];
    });
  }

  function clearFilters() {
    setActiveStatuses([]);
    setPathway("All pathways");
    setSearchApplicant("");
  }

  const activeFilterCount =
    activeStatuses.length + (pathway !== "All pathways" ? 1 : 0);

  // CHANGED: filters/sorts over real fetched data instead of the mock array,
  // and matches on the real field names.
  const results = useMemo(() => {
    return applicants
      .filter((applicant) => {
        const searchText = searchApplicant.toLowerCase().trim();

        const matchesSearch =
          searchText === "" ||
          applicant.first_name.toLowerCase().includes(searchText) ||
          applicant.last_name.toLowerCase().includes(searchText) ||
          applicant.student_number.toLowerCase().includes(searchText);

        const matchesStatus =
          activeStatuses.length === 0 ||
          (applicant.application_status !== null &&
            activeStatuses.includes(applicant.application_status));

        const matchesPathway =
          pathway === "All pathways" || applicant.source === pathway;

        return matchesSearch && matchesStatus && matchesPathway;
      })
      .sort((a, b) => {
        // CHANGED: nulls sort last regardless of direction — an applicant
        // with no verified marks isn't "worse than zero", they're unranked.
        // The old mock data had a number on every row so this case never arose.
        if (a.average === null && b.average === null) return 0;
        if (a.average === null) return 1;
        if (b.average === null) return -1;
        return sortDesc ? b.average - a.average : a.average - b.average;
      });
  }, [applicants, searchApplicant, activeStatuses, pathway, sortDesc]);

  // ADDED: small display helpers. The backend returns raw enum values
  // ("decision_pending", "csc05"); these render them readably without
  // changing what's actually stored or filtered on.
  function formatStatus(value: string | null): string {
    if (!value) return "—";
    return value.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
  }

  function formatPathway(value: string | null): string {
    if (!value) return "—";
    return value.toUpperCase();
  }

  return (
    <div className="app">
      <Sidebar role={role} active="applicants" />

      <main className="Main">
        <div className="page-header">
          <p className="page-subheader">Honours Admissions</p>
          <h1>Applicants</h1>
          <p className="page-subtitle">
            {loading
              ? "Loading applicants..."
              : `${results.length} of ${applicants.length} applicants`}
          </p>
        </div>

        {/* ADDED: real error surface — the mock version couldn't fail, so it
            had no error state at all. */}
        {loadError && <div className="error-message">{loadError}</div>}

        <div className="search-bar">
          <input
            type="text"
            value={searchApplicant}
            onChange={(e) => setSearchApplicant(e.target.value)}
            placeholder="Search for applicant by name or student number"
            className="search-input"
          />

          {searchApplicant && (
            <button
              type="button"
              className="clear-search-button"
              onClick={() => setSearchApplicant("")}
            >
              x
            </button>
          )}

          <button
            type="button"
            className="filter-button"
            onClick={() => setShowFilter((current) => !current)}
          >
            Filters
            {activeFilterCount > 0 && (
              <span className="filter-count">{activeFilterCount}</span>
            )}
          </button>

          <button
            type="button"
            className="sort-button"
            onClick={() => setSortDesc((current) => !current)}
          >
            Sort Average ↕
          </button>
        </div>

        {showFilter && (
          <div className="filter-panel">
            <div className="filter-section">
              <p className="filter-label">Application status</p>
              <div className="filter-options">
                {APPLICATION_STATUSES.map((status) => {
                  const active = activeStatuses.includes(status.value);
                  return (
                    <button
                      key={status.value}
                      type="button"
                      className={active ? "filter-option active" : "filter-option"}
                      onClick={() => toggleFilter(status.value)}
                    >
                      {status.label}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* CHANGED: was "Academic plan" with invented SH001CSC05 values.
                This is the applicant's pathway (Applicant.source), which is
                what the backend actually stores — CSC05/CSC06 are pathways
                within one programme, not separate programmes. */}
            <div className="filter-section">
              <p className="filter-label">Pathway</p>
              <select
                value={pathway}
                onChange={(e) => setPathway(e.target.value)}
                className="filter-select"
              >
                <option>All pathways</option>
                {PATHWAYS.map((p) => (
                  <option key={p.value} value={p.value}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>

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

        <div className="applicant-table-container">
          {loading ? (
            <div className="no-results">Loading...</div>
          ) : results.length === 0 ? (
            <div className="no-results">
              No applicants match your search or filters.
            </div>
          ) : (
            <table className="applicant-table">
              <thead>
                <tr>
                  <th>Student Number</th>
                  <th>First Name</th>
                  <th>Last Name</th>
                  <th>Pathway</th>
                  <th>Average</th>
                  <th>Status</th>
                  <th>Decision</th>
                </tr>
              </thead>

              <tbody>
                {results.map((applicant) => (
                  <tr
                    key={applicant.id}
                    // CHANGED: routes by student_number, which is what the
                    // ApplicantDetails route param (:campusID) receives. That
                    // page is still on mock data — wiring it up is a separate
                    // task, partly blocked on the committee-voting decision.
                    onClick={() => navigate(`/applicants/${applicant.student_number}`)}
                    className="applicant-row"
                  >
                    <td>
                      <p className="applicant-id">{applicant.student_number}</p>
                    </td>

                    <td>
                      <div className="applicant-name">
                        <p className="applicant-full-name">{applicant.first_name}</p>
                      </div>
                    </td>

                    <td>
                      <div className="applicant-name">
                        <p className="applicant-full-name">{applicant.last_name}</p>
                      </div>
                    </td>

                    <td>{formatPathway(applicant.source)}</td>

                    {/* CHANGED: shows "—" rather than 0 when average is null.
                        An applicant with no verified marks hasn't scored zero
                        — they're simply not rankable yet. Imports create marks
                        as PENDING_VERIFICATION, so this is the normal state
                        until marks are verified. */}
                    <td>
                      {applicant.average !== null ? `${applicant.average}%` : "—"}
                    </td>

                    <td>{formatStatus(applicant.application_status)}</td>

                    <td>{formatStatus(applicant.decision_status)}</td>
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