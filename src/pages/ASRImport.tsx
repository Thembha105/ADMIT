import React, {useState} from "react";
import { NavLink } from "react-router-dom";
import "../index.css";

function ASRImport() {

    const [selectedFile, setSelectedFile] = useState<File | null>(null);

    function handleFileChange(event: React.ChangeEvent<HTMLInputElement>)
    {
        const file = event.target.files?.[0];

        if (file) {
            setSelectedFile(file);
        }
    }

    function handleUpload() {
        if (!selectedFile) {
            alert("Please select an ASR file first.")
            return;
        }

        alert(`Uploading ${selectedFile.name}`);
    }

    return (
        <div className="app">

            <aside className="sidebar"> 
            
                <h2>ADMIT</h2>

                <NavLink to="/dashboard" className="sidebar-item">
                    Dashboard
                </NavLink>

                <NavLink to="/applicants" className="sidebar-item">
                    Applicants
                </NavLink>

                <NavLink to="/asr-import" className="sidebar-item active">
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

            <main className="Main">

                <h1>ASR Import</h1>
                <p> Upload the latest ASR spreadsheet.</p>

                <div className="upload-box">

                <h2>Upload ASR spreadsheet</h2>
                <p>Select an excel file containing application records.</p>

                <input 
                    type="file"
                    accept=".xlsx,.xls"
                    onChange={handleFileChange}
                />

                {selectedFile && (
                    <p> 
                        Selected file: {selectedFile.name}
                    </p>
                )}
                <button
                    className="upload-button"
                    onClick={handleUpload}
                >
                    Upload and Validate
                </button>
                </div>
            </main>
        </div>
    );
}

export default ASRImport;