import { useState } from "react";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { canEditCriteria, canViewCriteria } from "../types";

type ProgramCriteria = {
    acceptThreshold: number;
    rejectThreshold: number;
};

interface CriteriaProps {
    role: Role;
}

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

function Criteria({ role }: CriteriaProps) {
    const isEditor = canEditCriteria(role);
    const isViewer = canViewCriteria(role);

    const [criteria, setCriteria] = useState(DEFAULT_CRITERIA);
    const [totalSpaces, setTotalSpaces] = useState(100);
    
    const [csc05AcceptThreshold, setCsc05AcceptThreshold] = useState(
        DEFAULT_CRITERIA.CSC05.acceptThreshold
    );
    const [csc05RejectThreshold, setCsc05RejectThreshold] = useState(
        DEFAULT_CRITERIA.CSC05.rejectThreshold
    );

    const [csc06AcceptThreshold, setCsc06AcceptThreshold] = useState(
        DEFAULT_CRITERIA.CSC06.acceptThreshold
    );
    const [csc06RejectThreshold, setCsc06RejectThreshold] = useState(
        DEFAULT_CRITERIA.CSC06.rejectThreshold
    );

    const [saveMessage, setSaveMessage] = useState("");
    const [errorMessage, setErrorMessage] = useState("");

    const csc05Spaces = Math.round(totalSpaces * 0.8);
    const csc06Spaces = totalSpaces - csc05Spaces;

    function handleSaveCriteria(program: "CSC05" | "CSC06") {
        if (!isEditor) {
            setErrorMessage("You don't have permission to edit criteria.");
            setTimeout(() => setErrorMessage(""), 3000);
            return;
        }

        if (program === "CSC05") {
            if (csc05AcceptThreshold <= csc05RejectThreshold) {
                setErrorMessage("Accept threshold must be greater than reject threshold!");
                setTimeout(() => setErrorMessage(""), 3000);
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
            if (csc06AcceptThreshold <= csc06RejectThreshold) {
                setErrorMessage("Accept threshold must be greater than reject threshold!");
                setTimeout(() => setErrorMessage(""), 3000);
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
        setErrorMessage("");
        setTimeout(() => setSaveMessage(""), 3000);
    }

    function handleReset(program: "CSC05" | "CSC06") {
        if (!isEditor) {
            setErrorMessage("You don't have permission to edit criteria.");
            setTimeout(() => setErrorMessage(""), 3000);
            return;
        }

        if (program === "CSC05") {
            setCsc05AcceptThreshold(DEFAULT_CRITERIA.CSC05.acceptThreshold);
            setCsc05RejectThreshold(DEFAULT_CRITERIA.CSC05.rejectThreshold);
        } else {
            setCsc06AcceptThreshold(DEFAULT_CRITERIA.CSC06.acceptThreshold);
            setCsc06RejectThreshold(DEFAULT_CRITERIA.CSC06.rejectThreshold);
        }
        setSaveMessage("");
        setErrorMessage("");
    }

    // If user can't view, show permission denied
    if (!isViewer) {
        return (
            <div className="app">
                <Sidebar role={role} active="criteria" />
                <main className="Main">
                    <div className="page-header">
                        <p className="page-subheader">Honours Admissions</p>
                        <h1>Admissions Criteria</h1>
                    </div>
                    <div className="permission-denied">
                        <p>You don't have permission to view admissions criteria.</p>
                    </div>
                </main>
            </div>
        );
    }

    // Render a single program criteria section
    const renderProgramCriteria = (program: "CSC05" | "CSC06", title: string) => (
        <div className="program-criteria-card">
            <h2>{title}</h2>

            {/* Current Criteria Section - visible to all */}
            <div className="criteria-section-current">
                <h3>Current Criteria</h3>
                <div className="threshold-info">
                    <div className="threshold-item">
                        <label>Accept Threshold:</label>
                        <p className="threshold-value">
                            {criteria[program].acceptThreshold}%
                        </p>
                    </div>
                    <div className="threshold-item">
                        <label>Reject Threshold:</label>
                        <p className="threshold-value">
                            {criteria[program].rejectThreshold}%
                        </p>
                    </div>
                </div>
            </div>

            {/* Edit Criteria Section - only for editors */}
            {isEditor && (
                <div className="criteria-section-edit">
                    <h3>Edit Criteria</h3>
                    <div className="edit-form">
                        <div className="form-group">
                            <label htmlFor={`${program.toLowerCase()}-accept-threshold`}>
                                Accept Threshold (%):
                            </label>
                            <input
                                id={`${program.toLowerCase()}-accept-threshold`}
                                type="number"
                                min="0"
                                max="100"
                                value={program === "CSC05" ? csc05AcceptThreshold : csc06AcceptThreshold}
                                onChange={(e) => {
                                    const newValue = Number(e.target.value);
                                    program === "CSC05" 
                                        ? setCsc05AcceptThreshold(newValue)
                                        : setCsc06AcceptThreshold(newValue);
                                }}
                                className="form-input"
                            />
                        </div>

                        <div className="form-group">
                            <label htmlFor={`${program.toLowerCase()}-reject-threshold`}>
                                Reject Threshold (%):
                            </label>
                            <input
                                id={`${program.toLowerCase()}-reject-threshold`}
                                type="number"
                                min="0"
                                max="100"
                                value={program === "CSC05" ? csc05RejectThreshold : csc06RejectThreshold}
                                onChange={(e) => {
                                    const newValue = Number(e.target.value);
                                    program === "CSC05" 
                                        ? setCsc05RejectThreshold(newValue)
                                        : setCsc06RejectThreshold(newValue);
                                }}
                                className="form-input"
                            />
                        </div>

                        <div className="form-buttons">
                            <button
                                type="button"
                                className="btn-save"
                                onClick={() => handleSaveCriteria(program)}
                            >
                                Save {program} Criteria
                            </button>
                            <button
                                type="button"
                                className="btn-reset"
                                onClick={() => handleReset(program)}
                            >
                                Reset
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );

    // Main render
    return (
        <div className="app">
            <Sidebar role={role} active="criteria" />
            <main className="main">
                <div className="page-header">
                    <p className="page-subheader">Honours Admissions</p>
                    <h1>Admissions Criteria</h1>
                </div>

                {/* Status messages */}
                {saveMessage && <div className="success-message">{saveMessage}</div>}
                {errorMessage && <div className="error-message">{errorMessage}</div>}

                {/* Criteria sections */}
                <div className="criteria-container-programs">
                    {renderProgramCriteria("CSC05", "CS05 - Internal Students")}
                    {renderProgramCriteria("CSC06", "CS06 - External Students")}
                </div>
            </main>
        </div>
    );
}

export default Criteria;
