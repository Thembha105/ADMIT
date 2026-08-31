import React, {useState} from "react";
import { Navigate } from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";

// This describes what the backend will eventually return
interface ImportResults {
    recordsFound: number;
    existingUpdates: number;
    newApplicants: number;
    duplicateRecords: number;
}

interface ASRImportProps {
    role: Role;
}


function ASRImport({ role }: ASRImportProps) {
    if (role !== "admin") {
        return <Navigate to="/dashboard" replace />;
    }

    // Stores the selected Excel file
    const [selectedFile, setSelectedFile] = useState<File | null>(null);

    // Stores the results returned by the backend
    const [importResults, setImportResults] =
        useState<ImportResults | null>(null);

    // Shows whether the upload is currently happening
    const [isUploading, setIsUploading] = useState(false);

    // Stores any error message
    const [error, setError] = useState<string | null>(null);


    // Runs when user selects a file
    function handleFileChange(
        event: React.ChangeEvent<HTMLInputElement>
    ) {

        const file = event.target.files?.[0];

        if (file) {
            setSelectedFile(file);

            // Clear previous results/error
            setImportResults(null);
            setError(null);
        }
    }


    // Upload the ASR file
    async function handleUpload() {

        // Make sure a file was selected
        if (!selectedFile) {
            setError("Please select an ASR file first.");
            return;
        }

        setIsUploading(true);
        setError(null);

        try {

            /*
             * FormData allows us to send the Excel file
             * to the backend.
             */
            const formData = new FormData();

            formData.append("file", selectedFile);


            /*
             * THIS is where the frontend will communicate
             * with your backend.
             *
             * Example:
             *
             * POST http://localhost:8000/asr/import
             *
             * Your backend team can change this endpoint
             * later.
             */
            const response = await fetch(
                "http://localhost:8000/asr/import",
                {
                    method: "POST",
                    body: formData
                }
            );


            // Check whether backend returned an error
            if (!response.ok) {
                throw new Error(
                    "The ASR file could not be imported."
                );
            }


            /*
             * Convert backend response into JavaScript.
             *
             * We expect something like:
             *
             * {
             *   recordsFound: 500,
             *   existingUpdates: 450,
             *   newApplicants: 30,
             *   duplicateRecords: 1
             * }
             */
            const results: ImportResults =
                await response.json();


            // Store the results
            setImportResults(results);

        } catch (err) {

            setError(
                err instanceof Error
                    ? err.message
                    : "An unexpected error occurred."
            );

        } finally {

            setIsUploading(false);

        }
    }


    return (
        <div className="app">

            {/* SIDEBAR */}

            <Sidebar role={role} active="asr-import" />


            {/* MAIN CONTENT */}

<<<<<<< HEAD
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

            <main className="Main">
=======
            <main className="main">
>>>>>>> 12f0298 (updated role-based access)

                <h1>ASR Import</h1>

                <p className="page-subtitle">
                    Upload the latest ASR spreadsheet.
                </p>


                {/* UPLOAD SECTION */}

                <div className="upload-box">

                    <h2>Upload ASR spreadsheet</h2>

                    <p>
                        Select an Excel file containing
                        application records.
                    </p>


                    <input
                        type="file"
                        accept=".xlsx,.xls"
                        onChange={handleFileChange}
                    />


                    {/* Selected file */}

                    {selectedFile && (

                        <p>
                            Selected file:{" "}
                            <strong>
                                {selectedFile.name}
                            </strong>
                        </p>

                    )}


                    {/* Error */}

                    {error && (

                        <p className="error-message">
                            {error}
                        </p>

                    )}


                    {/* Upload button */}

                    <button
                        className="upload-button"
                        onClick={handleUpload}
                        disabled={isUploading}
                    >

                        {isUploading
                            ? "Uploading..."
                            : "Upload and Validate"
                        }

                    </button>

                </div>


                {/* IMPORT RESULTS */}

                {importResults && (

                    <div className="import-results">

                        <div className="result-header">

                            <h3>
                                Import Results
                            </h3>

                            <p>
                                Import Successful
                            </p>

                        </div>


                        <div className="results-grid">


                            <div className="result-item">

                                <p className="result-label">
                                    Records Found
                                </p>

                                <p className="result-value">
                                    {importResults.recordsFound}
                                </p>

                            </div>


                            <div className="result-item">

                                <p className="result-label">
                                    Existing Applicants Updated
                                </p>

                                <p className="result-value">
                                    {importResults.existingUpdates}
                                </p>

                            </div>


                            <div className="result-item">

                                <p className="result-label">
                                    New Applicants
                                </p>

                                <p className="result-value">
                                    {importResults.newApplicants}
                                </p>

                            </div>


                            <div className="result-item">

                                <p className="result-label">
                                    Duplicate Records
                                </p>

                                <p className="result-value">
                                    {importResults.duplicateRecords}
                                </p>

                            </div>


                        </div>

                    </div>

                )}

            </main>

        </div>
    );
}


export default ASRImport;