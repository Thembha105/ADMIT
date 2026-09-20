import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { canExportDecisions } from "../types";
import { apiDownload, apiFetch, ApiError } from "../api/client";//calling backend to downlaod



interface Program {
  id: number; //Only the id is needed to know which programme's decisions to show and export.
}

// POST /decisions/export/{program_id}
interface ExportResult {
  exported_count: number;
  file_path: string;
  file_name: string;      // this export run's file — what Download fetches
  download_name: string;  // ASR's name for it, e.g. "Decisions - 2026-09-20.xlsx"
  message: string;
}

interface ExportRow {
  "Campus Id": string;
  "Academic Plan": string;
  "Last Name": string;
  "First Name": string;
  "Decision": string; // stored wording from the DB
  // ADDED: not yet sent to the faculty, and not already in the latest ASR
  "New"?: boolean;
}

// ADDED: GET /decisions/mismatches/{program_id} — where this system and the
// faculty's records (latest ASR) disagree
interface Mismatch {
  "Campus Id": string;
  "Last Name": string;
  "First Name": string;
  "Decision": string | null;
  "ASR Program Action": string | null;
  "ASR Program Status": string | null;
  "ASR Program Reason"?: string | null;
  "Issue": string;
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

function badgeModifier(decision: string): string {
  if (decision.startsWith("Firm Offer")) return "accept";
  if (decision.startsWith("Conditional Offer")) return "conditional";
  if (decision.startsWith("Deny")) return "deny";
  return "";
}

function Decisions({ role }: DecisionsProps) {
  // Only admins export (backend permission "export_decisions")
  const canExport = canExportDecisions(role);

  const navigate = useNavigate();

  const [rows, setRows] = useState<ExportRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [searchDecision, setSearchDecision] = useState("");
  const [activeCategories, setActiveCategories] = useState<string[]>([]);
  const [academicPlan, setAcademicPlan] = useState("All academic plans");
  const [sortDesc, setSortDesc] = useState(true);
  const [showFilter, setShowFilter] = useState(true);
  // ADDED: the spec's workflow sends only NEW decisions to the faculty each
  // time, so this starts on; untick it to see and export everything.
  const [onlyNew, setOnlyNew] = useState(true);
  const [mismatches, setMismatches] = useState<Mismatch[]>([]);
  const [showMismatches, setShowMismatches] = useState(false);
  const [showExport, setShowExport] = useState(false);

  const [programId, setProgramId] = useState<number | null>(null);
  const [exportResult, setExportResult] = useState<ExportResult | null>(null);
  const [exportError, setExportError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState("");

  // Reads the export's own rows (so the table is exactly what the file will
  // contain) and the faculty-record mismatches. Used on load and again after
  // an export, so rows just sent stop showing as "New".
  async function loadDecisions(id: number, isCancelled: () => boolean = () => false) {
    const exportRows = await apiFetch<ExportRow[]>(`/decisions/export/${id}/preview`);
    if (isCancelled()) return;
    setRows(exportRows);

    // Loaded on its own so a failure here never hides the decisions themselves.
    try {
      const found = await apiFetch<Mismatch[]>(`/decisions/mismatches/${id}`);
      if (!isCancelled() && Array.isArray(found)) setMismatches(found);
    } catch {
      if (!isCancelled()) setMismatches([]);
    }
  }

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
        await loadDecisions(firstProgramId, () => cancelled);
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

  // Filter options are the decisions actually stored in the DB
  const decisionOptions = useMemo(
    () => Array.from(new Set(rows.map((row) => row.Decision))).sort(),
    [rows]
  );

  const activeFilterCount =
    activeCategories.length + (academicPlan !== "All academic plans" ? 1 : 0);

  // ADDED: the rows the export will write — the Decision, Academic Plan and
  // New filters, but not the search box (search is only for finding someone)
  const exportable = useMemo(
    () =>
      rows.filter(
        (row) =>
          (!onlyNew || row.New === true) &&
          (activeCategories.length === 0 || activeCategories.includes(row.Decision)) &&
          (academicPlan === "All academic plans" || row["Academic Plan"] === academicPlan)
      ),
    [rows, onlyNew, activeCategories, academicPlan]
  );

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

        const matchesNew = !onlyNew || row.New === true;

        return matchesSearch && matchesCategory && matchesPlan && matchesNew;
      })
      .sort((a, b) => {
        const order = a.Decision.localeCompare(b.Decision);
        return sortDesc ? order : -order;
      });
  }, [rows, searchDecision, activeCategories, academicPlan, sortDesc, onlyNew]);

  async function handleExport() {
    if (programId === null) {
      setExportError("No programme found to export.");
      return;
    }

    setExporting(true);
    setExportError("");
    try {
      // ADDED: the export uses the page's filters, so each stage can be
      // sent as its own list (e.g. only new Firm Offers for SH001CSC05)
      const params = new URLSearchParams();
      if (onlyNew) params.set("only_new", "true");
      activeCategories.forEach((decision) => params.append("decision", decision));
      if (academicPlan !== "All academic plans") params.set("academic_plan", academicPlan);
      const query = params.toString();

      const result = await apiFetch<ExportResult>(
        `/decisions/export/${programId}${query ? `?${query}` : ""}`,
        { method: "POST" }
      );
      setExportResult(result);
      setDownloadError("");
      setShowExport(true);
      // The exported rows are no longer "New" — refresh so they can't be
      // exported a second time by accident.
      await loadDecisions(programId);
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

  // Downloads exactly the file this export run wrote, and triggers a real
  // browser save
  async function handleDownload() {
    if (programId === null || exportResult === null) return;

    setDownloading(true);
    setDownloadError("");
    try {
      const { blob, filename } = await apiDownload(
        `/decisions/export/${programId}/download?file=${encodeURIComponent(exportResult.file_name)}`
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
      setDownloadError(err instanceof ApiError ? err.message : "Could not download the export file.");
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
                aria-label="Search decisions"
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
                Sort Decision {sortDesc ? "A–Z" : "Z–A"}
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
                    aria-label="Academic plan"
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

                <div className="filter-section">
                  <p className="filter-label">Send to faculty</p>
                  <label>
                    <input
                      type="checkbox"
                      checked={onlyNew}
                      onChange={(e) => setOnlyNew(e.target.checked)}
                    />{" "}
                    Only new decisions (not yet sent, and not already in the latest ASR)
                  </label>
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
                    disabled={exporting || exportable.length === 0}
                  >
                    {exporting ? "Generating export..." : "Generate Decision Export"}
                  </button>
                  <p className="export-hint">
                    Exports the {exportable.length} decision{exportable.length === 1 ? "" : "s"} matching
                    the filters above (the search box is not applied).
                  </p>
                  {exportError && <p className="error-message">{exportError}</p>}
                </>
              ) : null}
            </div>

            {/* ADDED: where this system and the faculty's records disagree */}
            {mismatches.length > 0 && (
              <div className="asr-mismatch-panel">
                <button
                  type="button"
                  className="asr-mismatch-toggle"
                  onClick={() => setShowMismatches((current) => !current)}
                >
                  ⚠ {mismatches.length === 1 ? "1 applicant disagrees" : `${mismatches.length} applicants disagree`}{" "}
                  with the faculty's records (latest ASR) {showMismatches ? "▲" : "▼"}
                </button>

                {showMismatches && (
                  <table className="applicant-table">
                    <thead>
                      <tr>
                        <th>Campus Id</th>
                        <th>Name</th>
                        <th>Decision here</th>
                        <th>Faculty record</th>
                        <th>Issue</th>
                      </tr>
                    </thead>
                    <tbody>
                      {mismatches.map((m) => (
                        <tr
                          key={m["Campus Id"]}
                          className="applicant-row"
                          onClick={() => navigate(`/applicants/${m["Campus Id"]}`)}
                        >
                          <td>{m["Campus Id"]}</td>
                          <td>{m["First Name"]} {m["Last Name"]}</td>
                          <td>{m.Decision ?? "—"}</td>
                          <td>
                            {[m["ASR Program Action"], m["ASR Program Status"], m["ASR Program Reason"]]
                              .filter(Boolean)
                              .join(" / ") || "—"}
                          </td>
                          <td>{m.Issue}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}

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
                <div className="no-results">
                  {onlyNew && rows.every((row) => row.New !== true)
                    ? "No new decisions since the last export. Untick \"Only new decisions\" to see all of them."
                    : "No decisions match your search or filters."}
                </div>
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
                          {row.New && <span className="new-tag">New</span>}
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
                  {/* ASR's own filename format, as sent by the backend */}
                  <p className="export-filename">📄 {exportResult?.download_name}</p>
                </div>

                <button
                  type="button"
                  className="btn-primary"
                  onClick={handleDownload}
                  disabled={downloading}
                >
                  {downloading ? "Downloading..." : "Download"}
                </button>
                {downloadError && <p className="error-message">{downloadError}</p>}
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
