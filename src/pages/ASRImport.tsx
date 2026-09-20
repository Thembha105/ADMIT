import React, { useState, useEffect } from "react";
import { Navigate } from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { canImportASR } from "../types";
import { apiFetch, apiUpload, ApiError } from "../api/client";

// Matches the real backend's Program shape (GET /api/programs/).
interface Program {
  id: number;
  name: string;
  code: string;
  convener_id: number | null;
  is_active: boolean;
  created_at: string;
}

interface ImportResult {
  id: number;
  program_id: number;
  applicants_created: number;
  applicants_updated: number;
  applications_created: number;
  marks_created: number;
  marks_updated: number;
  rows_skipped: number;
  rows_not_cs_honours: number;
  flagged_count: number;
  unrecognized_sheets: string[] | null; // sheets the importer couldn't identify
  imported_at: string;
}

interface ASRImportProps {
  role: Role;
}

// Admin-only. App.tsx's route already keeps other roles out, and the page
// also redirects them itself (see the check just before the return below).
function ASRImport({ role }: ASRImportProps) {
  // Fetches the real list from GET /api/programs/ and defaults to the first one. (considers programs being added in future)
  const [programs, setPrograms] = useState<Program[]>([]);
  const [selectedProgramId, setSelectedProgramId] = useState<number | null>(
    null
  );
  const [loadingPrograms, setLoadingPrograms] = useState(true);
  const [programsError, setProgramsError] = useState<string | null>(null);

  useEffect(() => {
    // Other roles are redirected below, so there is nothing to load for them
    if (!canImportASR(role)) return;
    apiFetch<Program[]>("/programs/")
      .then((data) => {
        setPrograms(data);
        if (data.length > 0) {
          setSelectedProgramId(data[0].id);
        }
      })
      .catch((err) => {
        // CHANGED: shown on the page — it used to be logged only, so a
        // backend outage looked like "No programme found".
        setProgramsError(
          err instanceof ApiError ? err.message : "Could not load programmes. Is the backend running?"
        );
      })
      .finally(() => setLoadingPrograms(false));
  }, [role]);

  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);

  /*  This explicitly checks the real filename extension and rejects anything else with a
  clear message, satisfying the team's own stated requirement:
   "File type must be validated as only excel type files accepted."*/
  const ALLOWED_EXTENSIONS = [".xlsx", ".xls", ".csv"];

  function isValidSpreadsheet(file: File): boolean {
    const name = file.name.toLowerCase();
    return ALLOWED_EXTENSIONS.some((ext) => name.endsWith(ext));
  }

  // This validates every selected file before accepting any of them.
  function handleFileChange(event: React.ChangeEvent<HTMLInputElement>) {
    const files = event.target.files;
    if (!files || files.length === 0) return;

    const fileArray = Array.from(files);
    const invalidFiles = fileArray.filter((f) => !isValidSpreadsheet(f));

    if (invalidFiles.length > 0) {
      setError(
        `${invalidFiles.map((f) => f.name).join(", ")} - only .xlsx, .xls or .csv files are accepted.`
      );
      setSelectedFiles([]);
      event.target.value = ""; // reset input so the same bad file can be re-picked after fixing it
      return;
    }

    setSelectedFiles(fileArray);
    setImportResult(null);
    setError(null);
  }

  const [importResult, setImportResult] = useState<ImportResult | null>(
    null
  );
  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleImport() {
    if (selectedFiles.length === 0) {
      setError("Please select at least one file first.");
      return;
    }
    if (selectedProgramId === null) {
      setError("No program available to import into.");
      return;
    }

    setIsUploading(true);
    setError(null);

    try {
      // This posts to the real endpoint, scoped to the selected program, with auth handled automatically by apiUpload().
      const result = await apiUpload<ImportResult>(
        `/imports/batch/${selectedProgramId}`,
        selectedFiles,
        "files"
      );
      setImportResult(result);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "An unexpected error occurred during import."
      );
    } finally {
      setIsUploading(false);
    }
  }

  // Non-admins are sent to the dashboard and never see the upload form.
  // This comes after every hook, so React always calls the hooks in the
  // same order (returning before them would break the Rules of Hooks).
  if (!canImportASR(role)) {
    return <Navigate to="/dashboard" replace />;
  }

  return (
    <div className="app">
      <Sidebar role={role} active="asr-import" />

      <main className="main">
        <h1>ASR Import</h1>
        {/* to explain that CSC05/CSC06 pathway since detection is automatic  */}
        <p className="page-subtitle">
          Upload the latest ASR spreadsheet. CSC05 (internal) and CSC06
          (external) applicants are detected automatically from the file -
          no need to separate them beforehand.
        </p>

        <div className="upload-box">
          <h2>Upload spreadsheet(s)</h2>
          <p>
            Select one or more Excel or CSV files containing application records.
          </p>

          {/*shows which real programme the import will target,
              fetched from the backend */}
          {loadingPrograms ? (
            <p>Loading programme...</p>
          ) : programsError ? (
            <p className="error-message">{programsError}</p>
          ) : programs.length === 0 ? (
            <p className="error-message">
              No programme found. Create a programme before importing.
            </p>
          ) : (
            <p>
              Importing into:{" "}
              <strong>
                {programs.find((p) => p.id === selectedProgramId)?.name}
              </strong>{" "}
              ({programs.find((p) => p.id === selectedProgramId)?.code})
            </p>
          )}

          {/* allows multiple files */}
          <input
            type="file"
            accept=".xlsx,.xls,.csv"
            multiple
            aria-label="Spreadsheet files to import"
            onChange={handleFileChange}
          />

          {selectedFiles.length > 0 && (
            <p>
              Selected:{" "}
              <strong>{selectedFiles.map((f) => f.name).join(", ")}</strong>
            </p>
          )}

          {error && <p className="error-message">{error}</p>}

          <button
            className="upload-button"
            onClick={handleImport}
            disabled={isUploading || loadingPrograms}
          >
            {isUploading ? "Uploading..." : "Upload"}
          </button>
        </div>

      
        {importResult && (
          <div className="import-results">
            <div className="result-header">
              <h3>Import Complete</h3>
              <p>Saved to the database.</p>
            </div>

            <div className="results-grid">
              <div className="result-item">
                <p className="result-label">Applicants Created</p>
                <p className="result-value">
                  {importResult.applicants_created}
                </p>
              </div>
              <div className="result-item">
                <p className="result-label">Applicants Updated</p>
                <p className="result-value">
                  {importResult.applicants_updated}
                </p>
              </div>
              <div className="result-item">
                <p className="result-label">Applications Created</p>
                <p className="result-value">
                  {importResult.applications_created}
                </p>
              </div>
              <div className="result-item">
                <p className="result-label">Marks Created</p>
                <p className="result-value">{importResult.marks_created}</p>
              </div>
              <div className="result-item">
                <p className="result-label">Marks Updated</p>
                <p className="result-value">{importResult.marks_updated}</p>
              </div>
              <div className="result-item">
                <p className="result-label">Rows Skipped</p>
                <p className="result-value">{importResult.rows_skipped}</p>
              </div>
              <div className="result-item">
                <p className="result-label">Other Programmes Ignored</p>
                <p className="result-value">{importResult.rows_not_cs_honours ?? 0}</p>
              </div>
              <div className="result-item">
                <p className="result-label">Flagged for Review</p>
                <p className="result-value">{importResult.flagged_count}</p>
              </div>
            </div>

            {/* ADDED: sheets the importer didn't recognise, so nothing is
                dropped without the admin knowing */}
            {importResult.unrecognized_sheets && importResult.unrecognized_sheets.length > 0 && (
              <p className="permission-info">
                Not imported (sheet not recognised):{" "}
                {importResult.unrecognized_sheets.join(", ")}
              </p>
            )}
          </div>
        )}
      </main>
    </div>
  );
}

export default ASRImport;
