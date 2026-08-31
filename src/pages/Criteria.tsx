import { useState } from "react";
import { NavLink } from "react-router-dom";
import "../index.css";

// Program Criteria type
type ProgramCriteria = {
    acceptThreshold: number;
    rejectThreshold: number;
};

// Default criteria
const DEFAULT_CRITERIA = {
    CSC05: {
        acceptThreshold: 82,
        rejectThreshold: 70
    },
    CSC06: {
        acceptThreshold: 75,
        rejectThreshold: 65
    }
};

function Criteria() {
    const [criteria, setCriteria] = useState(DEFAULT_CRITERIA);
    const [totalSpaces, setTotalSpaces] = useState(100);
    
    // CSC05 (Internal) edit state
    const [csc05AcceptThreshold, setCsc05AcceptThreshold] = useState(
        DEFAULT_CRITERIA.CSC05.acceptThreshold
    );
    const [csc05RejectThreshold, setCsc05RejectThreshold] = useState(
        DEFAULT_CRITERIA.CSC05.rejectThreshold
    );

    // CSC06 (External) edit state
    const [csc06AcceptThreshold, setCsc06AcceptThreshold] = useState(
        DEFAULT_CRITERIA.CSC06.acceptThreshold
    );
    const [csc06RejectThreshold, setCsc06RejectThreshold] = useState(
        DEFAULT_CRITERIA.CSC06.rejectThreshold
    );

    const [saveMessage, setSaveMessage] = useState("");

    // Calculate spaces
    const csc05Spaces = Math.round(totalSpaces * 0.8);
    const csc06Spaces = totalSpaces - csc05Spaces;

    // Save criteria for a program
    function handleSaveCriteria(program: "CSC05" | "CSC06") {
        if (program === "CSC05") {
            if (csc05AcceptThreshold < csc05RejectThreshold) {
                alert("Accept threshold must be greater than reject threshold!");
                return;
            }
            setCriteria({
                ...criteria,
                CSC05: {
                    acceptThreshold: csc05AcceptThreshold,
                    rejectThreshold: csc05RejectThreshold
                }
            });
        } else {
            if (csc06AcceptThreshold < csc06RejectThreshold) {
                alert("Accept threshold must be greater than reject threshold!");
                return;
            }
            setCriteria({
                ...criteria,
                CSC06: {
                    acceptThreshold: csc06AcceptThreshold,
                    rejectThreshold: csc06RejectThreshold
                }
            });
        }

        setSaveMessage(`${program} criteria saved successfully!`);
        setTimeout(() => setSaveMessage(""), 3000);
    }

    // Reset to defaults
    function handleReset(program: "CSC05" | "CSC06") {
        if (program === "CSC05") {
            setCsc05AcceptThreshold(DEFAULT_CRITERIA.CSC05.acceptThreshold);
            setCsc05RejectThreshold(DEFAULT_CRITERIA.CSC05.rejectThreshold);
        } else {
            setCsc06AcceptThreshold(DEFAULT_CRITERIA.CSC06.acceptThreshold);
            setCsc06RejectThreshold(DEFAULT_CRITERIA.CSC06.rejectThreshold);
        }
        setSaveMessage("");
    }

    return (
        <div className="app">
            {/* Sidebar section */}
            <aside className="sidebar">
                <h2>ADMIT</h2>

                <NavLink to="/dashboard" className="sidebar-item">
                    Dashboard
                </NavLink>

                <NavLink to="/applicants" className="sidebar-item">
                    Applicants
                </NavLink>

                <NavLink to="/asr-import" className="sidebar-item">
                    ASR Import
                </NavLink>

                <NavLink to="/criteria" className="sidebar-item active">
                    Criteria
                </NavLink>

                <NavLink to="/decisions" className="sidebar-item">
                    Decisions
                </NavLink>

                <NavLink to="/" className="sidebar-item">
                    Logout
                </NavLink>
            </aside>

            {/* Main content */}
            <main className="Main">
                {/* Page header */}
                <div className="page-header">
                    <p className="page-subheader">
                        Honours Admissions
                    </p>

                    <h1>Admissions Criteria</h1>

                    <p className="page-subtitle">
                        Configure acceptance thresholds and available spaces
                    </p>
                </div>

                {/* Success message */}
                {saveMessage && (
                    <div className="success-message">
                        {saveMessage}
                    </div>
                )}

                {/* Total Spaces Section */}
                <div className="total-spaces-section">
                    <h2>Computer Science Total Spaces</h2>
                    
                    <div className="spaces-config">
                        <div className="total-space-input">
                            <label htmlFor="total-spaces">
                                Total CS Spaces:
                            </label>
                            <input
                                id="total-spaces"
                                type="number"
                                min="1"
                                value={totalSpaces}
                                onChange={(e) =>
                                    setTotalSpaces(Number(e.target.value))
                                }
                                className="form-input-large"
                            />
                        </div>

                        <div className="space-distribution">
                            <div className="space-card internal">
                                <p className="space-label">CS05 (Internal)</p>
                                <p className="space-number">{csc05Spaces}</p>
                
                            </div>

                            <div className="space-card external">
                                <p className="space-label">CS06 (External)</p>
                                <p className="space-number">{csc06Spaces}</p>
                            </div>
                        </div>
                    </div>
                </div>

                {/* Criteria container */}
                <div className="criteria-container-programs">
                    {/* CSC05 (Internal) */}
                    <div className="program-criteria-card">
                        <h2>CS05 - Internal Students</h2>

                        {/* Current Criteria Section */}
                        <div className="criteria-section-current">
                            <h3>Current Criteria</h3>

                            <div className="threshold-info">
                                <div className="threshold-item">
                                    <label>Accept Threshold:</label>
                                    <p className="threshold-value">
                                        {criteria.CSC05.acceptThreshold}
                                    </p>
                                </div>

                                <div className="threshold-item">
                                    <label>Reject Threshold:</label>
                                    <p className="threshold-value">
                                        {criteria.CSC05.rejectThreshold}
                                    </p>
                                </div>

                            </div>
                        </div>

                        {/* Edit Criteria Section */}
                        <div className="criteria-section-edit">
                            <h3>Edit Criteria</h3>

                            <div className="edit-form">
                                {/* Accept Threshold */}
                                <div className="form-group">
                                    <label htmlFor="csc05-accept-threshold">
                                        Accept Threshold (%):
                                    </label>
                                    <input
                                        id="csc05-accept-threshold"
                                        type="number"
                                        min="0"
                                        max="100"
                                        value={csc05AcceptThreshold}
                                        onChange={(e) =>
                                            setCsc05AcceptThreshold(Number(e.target.value))
                                        }
                                        className="form-input"
                                    />
                                </div>

                                {/* Reject Threshold */}
                                <div className="form-group">
                                    <label htmlFor="csc05-reject-threshold">
                                        Reject Threshold (%):
                                    </label>
                                    <input
                                        id="csc05-reject-threshold"
                                        type="number"
                                        min="0"
                                        max="100"
                                        value={csc05RejectThreshold}
                                        onChange={(e) =>
                                            setCsc05RejectThreshold(Number(e.target.value))
                                        }
                                        className="form-input"
                                    />
                                </div>

                                {/* Buttons */}
                                <div className="form-buttons">
                                    <button
                                        type="button"
                                        className="btn-save"
                                        onClick={() => handleSaveCriteria("CSC05")}
                                    >
                                        Save CS05 Criteria
                                    </button>

                                    <button
                                        type="button"
                                        className="btn-reset"
                                        onClick={() => handleReset("CSC05")}
                                    >
                                        Reset
                                    </button>
                                </div>
                            </div>
                        </div>
                    </div>

                    {/* CSC06 (External) */}
                    <div className="program-criteria-card">
                        <h2>CS06 - External Students</h2>

                        {/* Current Criteria Section */}
                        <div className="criteria-section-current">
                            <h3>Current Criteria</h3>

                            <div className="threshold-info">
                                <div className="threshold-item">
                                    <label>Accept Threshold:</label>
                                    <p className="threshold-value">
                                        {criteria.CSC06.acceptThreshold}
                                    </p>
                                </div>

                                <div className="threshold-item">
                                    <label>Reject Threshold:</label>
                                    <p className="threshold-value">
                                        {criteria.CSC06.rejectThreshold}
                                    </p>
                                </div>0
                            </div>
                        </div>

                        {/* Edit Criteria Section */}
                        <div className="criteria-section-edit">
                            <h3>Edit Criteria</h3>

                            <div className="edit-form">
                                {/* Accept Threshold */}
                                <div className="form-group">
                                    <label htmlFor="csc06-accept-threshold">
                                        Accept Threshold (%):
                                    </label>
                                    <input
                                        id="csc06-accept-threshold"
                                        type="number"
                                        min="0"
                                        max="100"
                                        value={csc06AcceptThreshold}
                                        onChange={(e) =>
                                            setCsc06AcceptThreshold(Number(e.target.value))
                                        }
                                        className="form-input"
                                    />
                                </div>

                                {/* Reject Threshold */}
                                <div className="form-group">
                                    <label htmlFor="csc06-reject-threshold">
                                        Reject Threshold (%):
                                    </label>
                                    <input
                                        id="csc06-reject-threshold"
                                        type="number"
                                        min="0"
                                        max="100"
                                        value={csc06RejectThreshold}
                                        onChange={(e) =>
                                            setCsc06RejectThreshold(Number(e.target.value))
                                        }
                                        className="form-input"
                                    />
                                </div>

                                {/* Buttons */}
                                <div className="form-buttons">
                                    <button
                                        type="button"
                                        className="btn-save"
                                        onClick={() => handleSaveCriteria("CSC06")}
                                    >
                                        Save CS06 Criteria
                                    </button>

                                    <button
                                        type="button"
                                        className="btn-reset"
                                        onClick={() => handleReset("CSC06")}
                                    >
                                        Reset
                                    </button>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </main>
        </div>
    );
}

export default Criteria;