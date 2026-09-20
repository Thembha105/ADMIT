import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { canEnterMarks } from "../types";
import { apiFetch, ApiError } from "../api/client";

// Marks entry — typed in directly instead of the download / fill in /
// upload spreadsheet round trip. The administrator enters UCT (CSC05) marks
// looked up in PeopleSoft; the convener and committee enter CSC06 marks read
// off transcripts. Every saved mark counts as verified.

const COURSES = ["CSC2001F", "CSC2002S", "CSC3002F", "CSC3003S"] as const;

// One row of GET /api/marks/grid/{program_id}
interface GridRow {
  applicant_id: number;
  student_number: string;
  first_name: string;
  last_name: string;
  source: "csc05" | "csc06";
  institution: string | null;
  marks: Record<string, { mark: number; status: string | null }>;
  average: number | null;
}

interface Program {
  id: number;
}

interface MarksProps {
  role: Role;
}

// What's typed in each cell, keyed "applicantId:course"
type Drafts = Record<string, string>;

function cellKey(applicantId: number, course: string): string {
  return `${applicantId}:${course}`;
}

function savedValue(row: GridRow, course: string): string {
  const mark = row.marks[course];
  return mark ? String(mark.mark) : "";
}

function Marks({ role }: MarksProps) {
  const userCanEnter = canEnterMarks(role);
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [rows, setRows] = useState<GridRow[]>([]);
  const [programId, setProgramId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [search, setSearch] = useState(searchParams.get("q") ?? "");
  const [pathway, setPathway] = useState("all");
  const [onlyMissing, setOnlyMissing] = useState(false);

  const [drafts, setDrafts] = useState<Drafts>({});
  const [savingId, setSavingId] = useState<number | null>(null);
  const [rowErrors, setRowErrors] = useState<Record<number, string>>({});
  const [savedId, setSavedId] = useState<number | null>(null);

  async function loadGrid(id: number) {
    const grid = await apiFetch<GridRow[]>(`/marks/grid/${id}`);
    setRows(grid);
  }

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const programs = await apiFetch<Program[]>("/programs/");
        if (cancelled) return;
        if (programs.length === 0) {
          setLoadError("No programme found. Create a programme before entering marks.");
          return;
        }
        setProgramId(programs[0].id);
        const grid = await apiFetch<GridRow[]>(`/marks/grid/${programs[0].id}`);
        if (cancelled) return;
        setRows(grid);
      } catch (err) {
        if (cancelled) return;
        setLoadError(
          err instanceof ApiError ? err.message : "Could not load marks. Is the backend running?"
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

  const results = useMemo(() => {
    const text = search.toLowerCase().trim();
    return rows.filter((row) => {
      const matchesSearch =
        text === "" ||
        row.student_number.toLowerCase().includes(text) ||
        `${row.first_name} ${row.last_name}`.toLowerCase().includes(text);
      const matchesPathway = pathway === "all" || row.source === pathway;
      const matchesMissing =
        !onlyMissing || COURSES.some((course) => row.marks[course] === undefined);
      return matchesSearch && matchesPathway && matchesMissing;
    });
  }, [rows, search, pathway, onlyMissing]);

  function draftValue(row: GridRow, course: string): string {
    const key = cellKey(row.applicant_id, course);
    return key in drafts ? drafts[key] : savedValue(row, course);
  }

  function changedCourses(row: GridRow): string[] {
    return COURSES.filter((course) => draftValue(row, course).trim() !== savedValue(row, course));
  }

  function setDraft(row: GridRow, course: string, value: string) {
    setDrafts((current) => ({ ...current, [cellKey(row.applicant_id, course)]: value }));
    setSavedId(null);
  }

  async function saveRow(row: GridRow) {
    if (programId === null) return;
    const changed = changedCourses(row);

    // Check every changed cell before sending anything
    for (const course of changed) {
      const text = draftValue(row, course).trim();
      const value = Number(text);
      if (text !== "" && (Number.isNaN(value) || value < 0 || value > 100)) {
        setRowErrors((e) => ({ ...e, [row.applicant_id]: `${course}: enter a mark from 0 to 100, or leave it blank.` }));
        return;
      }
    }

    setSavingId(row.applicant_id);
    setRowErrors((e) => ({ ...e, [row.applicant_id]: "" }));
    try {
      for (const course of changed) {
        const text = draftValue(row, course).trim();
        await apiFetch(`/marks/applicant/${row.applicant_id}/course/${course}`, {
          method: "PUT",
          body: { mark: text === "" ? null : Number(text) },
        });
      }
      await loadGrid(programId);
      setDrafts((current) => {
        const next = { ...current };
        COURSES.forEach((course) => delete next[cellKey(row.applicant_id, course)]);
        return next;
      });
      setSavedId(row.applicant_id);
    } catch (err) {
      setRowErrors((e) => ({
        ...e,
        [row.applicant_id]: err instanceof ApiError ? err.message : "Could not save these marks.",
      }));
    } finally {
      setSavingId(null);
    }
  }

  return (
    <div className="app">
      <Sidebar role={role} active="marks" />

      <main className="main">
        <div className="page-header">
          <p className="page-subheader">Honours Admissions</p>
          <h1>Marks</h1>
          <p className="page-subtitle">
            {loading
              ? "Loading marks..."
              : `${results.length} of ${rows.length} applicants — UCT applicants are ranked on the best 3 of these 4 courses`}
          </p>
        </div>

        {loadError && <div className="error-message">{loadError}</div>}

        <div className="search-bar">
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by name or Campus Id"
            aria-label="Search applicants"
            className="search-input"
          />
          {search && (
            <button type="button" className="clear-search-button" onClick={() => setSearch("")}>
              x
            </button>
          )}
        </div>

        <div className="filter-panel">
          <div className="filter-section">
            <p className="filter-label">Academic plan</p>
            <select
              value={pathway}
              aria-label="Academic plan"
              onChange={(e) => setPathway(e.target.value)}
              className="filter-select"
            >
              <option value="all">All academic plans</option>
              <option value="csc05">SH001CSC05 (UCT)</option>
              <option value="csc06">SH001CSC06 (other universities)</option>
            </select>
          </div>

          <div className="filter-section">
            <label className="filter-label">
              <input
                type="checkbox"
                checked={onlyMissing}
                onChange={(e) => setOnlyMissing(e.target.checked)}
              />{" "}
              Only applicants with missing marks
            </label>
          </div>
        </div>

        <div className="applicant-table-container">
          {loading ? (
            <div className="no-results">Loading...</div>
          ) : results.length === 0 ? (
            <div className="no-results">No applicants match your search or filters.</div>
          ) : (
            <table className="applicant-table">
              <thead>
                <tr>
                  <th>Campus Id</th>
                  <th>Name</th>
                  <th>Academic Plan</th>
                  {COURSES.map((course) => (
                    <th key={course}>{course}</th>
                  ))}
                  <th>Average</th>
                  {userCanEnter && <th></th>}
                </tr>
              </thead>

              <tbody>
                {results.map((row) => {
                  const changed = changedCourses(row);
                  return (
                    <tr key={row.applicant_id}>
                      <td>
                        <button
                          type="button"
                          className="link-button applicant-id"
                          onClick={() => navigate(`/applicants/${row.student_number}`)}
                        >
                          {row.student_number}
                        </button>
                      </td>
                      <td>
                        {row.first_name} {row.last_name}
                        {row.source === "csc06" && row.institution && (
                          <div className="mark-institution">{row.institution}</div>
                        )}
                      </td>
                      <td>SH001{row.source.toUpperCase()}</td>

                      {COURSES.map((course) => {
                        const status = row.marks[course]?.status;
                        return (
                          <td key={course}>
                            {userCanEnter ? (
                              <input
                                type="number"
                                min={0}
                                max={100}
                                step="0.1"
                                className="mark-input"
                                aria-label={`${row.student_number} ${course}`}
                                value={draftValue(row, course)}
                                onChange={(e) => setDraft(row, course, e.target.value)}
                              />
                            ) : (
                              savedValue(row, course) || "—"
                            )}
                            {status && status !== "verified" && (
                              <div className="mark-status">{status.replace(/_/g, " ")}</div>
                            )}
                          </td>
                        );
                      })}

                      <td>{row.average !== null ? `${row.average}%` : "—"}</td>

                      {userCanEnter && (
                        <td>
                          <button
                            type="button"
                            className="btn-primary"
                            disabled={changed.length === 0 || savingId === row.applicant_id}
                            onClick={() => saveRow(row)}
                          >
                            {savingId === row.applicant_id ? "Saving..." : "Save"}
                          </button>
                          {savedId === row.applicant_id && changed.length === 0 && (
                            <div className="mark-saved">Saved</div>
                          )}
                          {rowErrors[row.applicant_id] && (
                            <div className="error-message">{rowErrors[row.applicant_id]}</div>
                          )}
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      </main>
    </div>
  );
}

export default Marks;
