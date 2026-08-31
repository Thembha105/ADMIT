import React, { useMemo, useState } from "react";
import {useParams, useNavigate, NavLink } from "react-router-dom";
import "../index.css";
import Applicants from "./Applicants";



function ApplicantDetails() {
    //Retrieve campusID of applicant from URL to navigate into more of their details
    const {campusID} = useParams();
    const navigate = useNavigate();

    //dummy data for now
    const applicant = {
        campusID: "MLKRAN020",
        name: "Ranjeet",
        surname: "Ndlovu",
        email: "ranjeetn@gmail.com",
        citizenship: "South African",
        academicPlan: "SH001CSC05",

        status: "Under Reviwe",

        csc2001f: 76,
        csc2002s: 80,
        csc3002f: 60,
        csc3003s: 79,

        average: 78,

        transcript: "Motivation.pdf",
        motivation: "Motivation.pdf",

        decision: "pending"

    };

    return (
        <div className="app">
            {/* Sidebar section */}
            <aside className="sidebar">
                <h2>ADMIT</h2>
                   
                    <NavLink to="/dashboard" className="sidebar-item">
                        Dashboard
                    </NavLink>
    
                    <NavLink to="/applicants" className="sidebar-item active">
                        Applicants
                    </NavLink>
    
                    <NavLink to="/asr-import" className="sidebar-item">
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

            {/* Main section */}
            <main className="main">

                {/*Button to go to applicants page */}
                <button 
                    className="back-button"
                    onClick={() => navigate("/applicants")} 
                >
                     Back to Applicants
                </button>
                
                    <div className="applicant-header">

                        <h1>Applicant Details</h1>

                        <h2>{applicant.name} {applicant.surname}</h2>

                        <p className="applicant-id-large">
                            Campus ID:{applicant.campusID}
                        </p>
                        
                    </div>

                    <span className="status-badge status-under-review">
                        {applicant.status}
                    </span>

                    <div className="details-card">
                        <h2>Personal information</h2>
                        <p>Email: {applicant.email}</p>
                        <p>Citizenship: {applicant.citizenship}</p>
                        <p>X: {applicant.campusID}</p>

                    </div>
                        
                    <div>
                        <h2>Application</h2>
                        <p>Academic plan: {applicant.academicPlan}</p>
                        <p>Status: {applicant.status}</p>
                    </div>

                    <div>
                        <h2>Marks</h2>
                        <p>CSC2001F: {applicant.csc2001f} </p>
                        <p>CSS2002S: {applicant.csc2002s}</p>
                        <p>CSC3002F: {applicant.csc3002f}</p>
                        <p>CSS3003S: {applicant.csc3003s}</p>

                        <p>Average: {applicant.average}</p>
                    </div>

                    <div>
                        <h2>Documents</h2>
                        <p>Transcript: {applicant.transcript}</p>
                        <p>Motivation: {applicant.motivation}</p>
                    </div>

                    <div>
                        <h3>Decision</h3>
                        <p>Admission decision status: {applicant.decision}</p>
                    </div>
            </main>    
        </div>
        
    )

}

export default ApplicantDetails;