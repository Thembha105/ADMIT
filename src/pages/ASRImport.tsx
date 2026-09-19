import React, { useState, useEffect } from "react";
import { Navigate } from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
// ADDED: pulls in the shared API client instead of calling fetch() directly
// in this file. apiUpload() handles the auth header and multipart upload
// for us — the original file's raw fetch() call had neither.
import { apiFetch, apiUpload, ApiError } from "../api/client";

// ADDED: matches the real backend's Program shape (GET /api/programs/).
interface Program {
  id: number;
  name: string;
  code: string;
  convener_id: number | null;
  is_active: boolean;
  created_at: string;
}

// CHANGED: replaces the old `ImportResults` interface.
// OLD fields (recordsFound, existingUpdates, newApplicants, duplicateRecords)
// were guessed and don't exist on the backend at all.
// NEW fields below are copied directly from import_service.py's real
// return dict for the batch-import endpoint.
interface ImportResult {
  id: number;
  program_id: number;
  applicants_created: number;
  applicants_updated: number;
  applications_created: number;
  marks_created: number;
  marks_updated: number;
  rows_skipped: number;
  flagged_count: number;
  imported_at: string;
}

interface ASRImportProps {
  role: Role;
}

function ASRImport({ role }: ASRImportProps) {
  // UNCHANGED: same admin-only guard as the original file.
  if (role !== "admin") {
    return <Navigate to="/dashboard" replace />;
  }

  // ADDED: the original file had no concept of "program" at all — it
  // posted to one hardcoded URL with no program_id in it. The real
  // backend requires a program_id on the import endpoint (imports are
  // scoped per programme).
  //
  // Rather than hardcoding program_id = 1, this fetches the real list
  // from GET /api/programs/ and defaults to the first one. This means
  // if a second programme is ever added to the system, this page keeps
  // working correctly with zero code changes here.
  const [programs, setPrograms] = useState<Program[]>([]);
  const [selectedProgramId, setSelectedProgramId] = useState<number | null>(
    null
  );
  const [loadingPrograms, setLoadingPrograms] = useState(true);

  useEffect(() => {
    apiFetch<Program[]>("/programs/")
      .then((data) => {
        setPrograms(data);
        if (data.length > 0) {
          setSelectedProgramId(data[0].id);
        }
      })
      .catch((err) => {
        console.error("Failed to load programs:", err);
      })
      .finally(() => setLoadingPrograms(false));
  }, []);

  // CHANGED: original only accepted a single file (`selectedFile: File | null`
  // via event.target.files?.[0]). The real backend's import endpoint takes
  // a LIST of files (one import can be an ASR file + a separate marks file
  // together), so this is now File[], and the input below has `multiple`.
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);

  // ADDED: this whole validation block is new. The original file only had
  // accept=".xlsx,.xls" on the <input>, which is a soft browser hint only —
  // a user can still choose "All Files" and pick anything. This explicitly
  // checks the real filename extension and rejects anything else with a
  // clear message, satisfying the team's own stated requirement:
  // "File type must be validated as only excel type files accepted."
  const ALLOWED_EXTENSIONS = [".xlsx", ".xls", ".csv"];

  function isValidSpreadsheet(file: File): boolean {
    const name = file.name.toLowerCase();
    return ALLOWED_EXTENSIONS.some((ext) => name.endsWith(ext));
  }

  // CHANGED: original handleFileChange just stored whatever single file
  // was picked, with no validation at all. This version validates every
  // selected file before accepting any of them.
  function handleFileChange(event: React.ChangeEvent<HTMLInputElement>) {
    const files = event.target.files;
    if (!files || files.length === 0) return;

    const fileArray = Array.from(files);
    const invalidFiles = fileArray.filter((f) => !isValidSpreadsheet(f));

    if (invalidFiles.length > 0) {
      setError(
        `${invalidFiles.map((f) => f.name).join(", ")} — only .xlsx, .xls or .csv files are accepted.`
      );
      setSelectedFiles([]);
      event.target.value = ""; // reset input so the same bad file can be re-picked after fixing it
      return;
    }

    setSelectedFiles(fileArray);
    setImportResult(null);
    setError(null);
  }

  // CHANGED: this is the committing import — direct equivalent of the
  // original file's only upload function (handleUpload), renamed to
  // handleImport for clarity.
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
      // CHANGED: original posted to "http://localhost:8000/asr/import"
      // (a URL that doesn't exist on the real backend) with no program_id
      // and no auth header. This posts to the real endpoint, scoped to
      // the selected program, with auth handled automatically by apiUpload().
      const result = await apiUpload<ImportResult>(
        `/imports/batch/${selectedProgramId}`,
        selectedFiles,
        "files" // CHANGED: real backend expects field name "files" (plural), not "file"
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

  return (
    <div className="app">
      {/* UNCHANGED: same sidebar usage as the original */}
      <Sidebar role={role} active="asr-import" />

      <main className="main">
        <h1>ASR Import</h1>
        {/* CHANGED: subtitle updated to explain that CSC05/CSC06 pathway
            detection is automatic — confirmed in import_service.py that
            the backend reads each row's academic plan and assigns the
            pathway itself. No manual toggle needed. */}
        <p className="page-subtitle">
          Upload the latest ASR spreadsheet. CSC05 (internal) and CSC06
          (external) applicants are detected automatically from the file —
          no need to separate them beforehand.
        </p>

        <div className="upload-box">
          <h2>Upload spreadsheet(s)</h2>
          <p>
            Select one or more Excel or CSV files containing application records.
          </p>

          {/* ADDED: shows which real programme the import will target,
              fetched from the backend rather than assumed. */}
          {loadingPrograms ? (
            <p>Loading programme...</p>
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

          {/* CHANGED: added `multiple` — original only allowed one file. */}
          <input
            type="file"
            accept=".xlsx,.xls,.csv"
            multiple
            onChange={handleFileChange}
          />

          {selectedFiles.length > 0 && (
            <p>
              Selected:{" "}
              <strong>{selectedFiles.map((f) => f.name).join(", ")}</strong>
            </p>
          )}

          {error && <p className="error-message">{error}</p>}

          {/* UNCHANGED in spirit: one button, same as the original's
              "Upload and Validate" — just renamed and pointed at the
              real endpoint. */}
          <button
            className="upload-button"
            onClick={handleImport}
            disabled={isUploading || loadingPrograms}
          >
            {isUploading ? "Uploading..." : "Upload"}
          </button>
        </div>

        {/* CHANGED: field names below were all wrong in the original
            (recordsFound, existingUpdates, newApplicants, duplicateRecords
            — none of these exist on the backend). Now matches the real
            ImportResult shape exactly. */}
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
                <p className="result-label">Flagged for Review</p>
                <p className="result-value">{importResult.flagged_count}</p>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

export default ASRImport;
