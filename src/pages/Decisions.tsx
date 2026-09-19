import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { apiDownload, apiFetch, ApiError } from "../api/client";//calling backend to downlaod



interface Program {
  id: number; //Only the id is needed, to know which programme's decisions to show and export.
}

interface ExportResult {
  exported_count: number;
  file_path: string;
  message: string;
}

interface ExportRow {
  "Campus Id": string;
  "Academic Plan": string;
  "Last Name": string;
  "First Name": string;
  "Decision": string; // stored wording from the DB, shown exactly as ASR receives it
}

// This export's columns, in the export's order.
const COLUMNS = [
  "Campus Id",
  "Academic Plan",
  "Last Name",
  "First Name",
  "Decision",
] as const;

interface DecisionsProps {
  role: Role;
}

const ACADEMIC_PLANS = ["SH001CSC05", "SH001CSC06"];

// Picks the badge colour modifier defined in index.css from the stored
// wording's opening words. Colour only — the text shown is never changed.
function badgeModifier(decision: string): string {
  if (decision.startsWith("Firm Offer")) return "accept";
  if (decision.startsWith("Conditional Offer")) return "conditional";
  if (decision.startsWith("Deny")) return "deny";
  return "";
}

// ASR's download filename, backend returns the file when it is downloaded.
function exportFileName(): string {
  return `Decisions - ${new Date().toISOString().split("T")[0]}.xlsx`;
}

function Decisions({ role }: DecisionsProps) {
  // The backend grants "export_decisions" to both admin 
  
  const canExport = role === "admin";

  const navigate = useNavigate();

  const [rows, setRows] = useState<ExportRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [searchDecision, setSearchDecision] = useState("");
  const [activeCategories, setActiveCategories] = useState<string[]>([]);
  const [academicPlan, setAcademicPlan] = useState("All academic plans");
  const [sortDesc, setSortDesc] = useState(true);
  const [showFilter, setShowFilter] = useState(true);
  const [showExport, setShowExport] = useState(false);

  const [programId, setProgramId] = useState<number | null>(null);
  const [exportResult, setExportResult] = useState<ExportResult | null>(null);
  const [exportError, setExportError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const programs = await apiFetch<Program[]>("/programs/");
        if (cancelled) return;

        if (programs.length === 0) {
          setLoadError("No programme found. Create a programme before viewing decisions.");
          return;
        }

        const firstProgramId = programs[0].id;
        setProgramId(firstProgramId);

        // reads the export's own rows rather than assembling them here from the applicants list 
        const exportRows = await apiFetch<ExportRow[]>(
          `/decisions/export/${firstProgramId}/preview`
        );
        if (cancelled) return;

        setRows(exportRows);
      } catch (err) {
        if (cancelled) return;
        setLoadError(
          err instanceof ApiError
            ? err.message
            : "Could not load decisions. Is the backend running?"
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

  function toggleFilter(category: string) {
    setActiveCategories((current) =>
      current.includes(category)
        ? current.filter((c) => c !== category)
        : [...current, category]
    );
  }

  function clearFilters() {
    setActiveCategories([]);
    setAcademicPlan("All academic plans");
    setSearchDecision("");
  }

  // Filter options are the decisions actually stored in the DB, not a fixed list.
  const decisionOptions = useMemo(
    () => Array.from(new Set(rows.map((row) => row.Decision))).sort(),
    [rows]
  );

  const activeFilterCount =
    activeCategories.length + (academicPlan !== "All academic plans" ? 1 : 0);

  const results = useMemo(() => {
    return rows
      .filter((row) => {
        const searchText = searchDecision.toLowerCase().trim();
        const fullName = `${row["First Name"]} ${row["Last Name"]}`.toLowerCase();

        const matchesSearch =
          searchText === "" ||
          fullName.includes(searchText) ||
          row["Campus Id"].toLowerCase().includes(searchText);

        const matchesCategory =
          activeCategories.length === 0 ||
          activeCategories.includes(row.Decision);

        const matchesPlan =
          academicPlan === "All academic plans" ||
          row["Academic Plan"] === academicPlan;

        return matchesSearch && matchesCategory && matchesPlan;
      })
      .sort((a, b) => {
        const order = a.Decision.localeCompare(b.Decision);
        return sortDesc ? order : -order;
      });
  }, [rows, searchDecision, activeCategories, academicPlan, sortDesc]);

  async function handleExport() {
    if (programId === null) {
      setExportError("No programme found to export.");
      return;
    }

    setExporting(true);
    setExportError("");
    try {
      const result = await apiFetch<ExportResult>(`/decisions/export/${programId}`, {
        method: "POST",
      });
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

  // Downloads the .xlsx the export and triggers a real browser save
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
      alert(err instanceof ApiError ? err.message : "Could not download the export file.");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="app">
      <Sidebar role={role} active="decisions" />

      <main className="main">
        {!showExport ? (
          <>
            <div className="page-header">
              <p className="page-subheader">Honours Admissions</p>

              <h1>Decisions</h1>

              <p className="page-subtitle">
                {loading
                  ? "Loading decisions..."
                  : `${results.length} of ${rows.length} decisions`}
              </p>
            </div>

            {loadError && <div className="error-message">{loadError}</div>}

            {/* Search, Filter and Sort buttons */}
            <div className="search-bar">
              <input
                type="text"
                value={searchDecision}
                onChange={(e) => setSearchDecision(e.target.value)}
                placeholder="Search by name or Campus Id"
                className="search-input"
              />

              {searchDecision && (
                <button
                  type="button"
                  className="clear-search-button"
                  onClick={() => setSearchDecision("")}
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
                Sort Decision 
              </button>
            </div>

            {showFilter && (
              <div className="filter-panel">
                <div className="filter-section">
                  <p className="filter-label">Decision</p>

                  <div className="filter-options">
                    {decisionOptions.map((category) => {
                      const active = activeCategories.includes(category);
                      return (
                        <button
                          key={category}
                          type="button"
                          className={active ? "filter-option active" : "filter-option"}
                          onClick={() => toggleFilter(category)}
                        >
                          {category}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="filter-section">
                  <p className="filter-label">Academic Plan</p>

                  <select
                    value={academicPlan}
                    onChange={(e) => setAcademicPlan(e.target.value)}
                    className="filter-select"
                  >
                    <option>All academic plans</option>
                    {ACADEMIC_PLANS.map((plan) => (
                      <option key={plan} value={plan}>
                        {plan}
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

            {/* Export admin - sits below the filters, above the table */}
            <div className="export-button-container">
              {canExport ? (
                <>
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={handleExport}
                    disabled={exporting || rows.length === 0}
                  >
                    {exporting ? "Generating export..." : "Generate Decision Export"}
                  </button>
                  {exportError && <p className="error-message">{exportError}</p>}
                </>
              ) : (
                <p className="permission-info">

                </p>
              )}
            </div>

            {/* the table's columns are the export's columns*/}
            <div className="applicant-table-container">
              {loading ? (
                <div className="no-results">Loading...</div>
              ) : rows.length === 0 ? (
                <div className="no-results">
                  No decisions ready for export yet. Applicants still under
                  review appear on the Applicants section.
                </div>
              ) : results.length === 0 ? (
                <div className="no-results">No decisions match your search or filters.</div>
              ) : (
                <table className="applicant-table">
                  <thead>
                    <tr>
                      {COLUMNS.map((column) => (
                        <th key={column}>{column}</th>
                      ))}
                    </tr>
                  </thead>

                  <tbody>
                    {results.map((row) => (
                      <tr
                        key={row["Campus Id"]}
                        className="applicant-row"
                        // Campus Id is the student number ApplicantDetails is routed by.
                        onClick={() => navigate(`/applicants/${row["Campus Id"]}`)}
                      >
                        <td>
                          <p className="applicant-id">{row["Campus Id"]}</p>
                        </td>
                        <td>{row["Academic Plan"]}</td>
                        <td>{row["Last Name"]}</td>
                        <td>{row["First Name"]}</td>
                        <td>
                          <span className={`decision-badge ${badgeModifier(row.Decision)}`}>
                            {row.Decision}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </>
        ) : (
          <>
            <div className="page-header">
              <p className="page-subheader">Honours Admissions</p>
              <h1>Decision Export</h1>
            </div>

            <div className="export-results-container">
              <div className="export-results">
                <p className="export-count">
                  {exportResult?.exported_count ?? 0} decisions exported.
                </p>

                <div className="export-file">
                  {/*ASR's filename format to show it is a decision */}
                  <p className="export-filename">📄 {exportFileName()}</p>
                </div>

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
