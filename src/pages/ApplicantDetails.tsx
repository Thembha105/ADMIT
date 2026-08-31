import { useState } from "react";
import {useParams, useNavigate} from "react-router-dom";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { canVote, canDecide } from "../types";


interface ApplicantDetailsProps {
    role: Role;
}

function ApplicantDetails({ role }: ApplicantDetailsProps) {
    const userCanVote = canVote(role);
    const userCanDecide = canDecide(role);

    //Retrieve campusID of applicant from URL to navigate into details
    const {campusID} = useParams();

    //Navigate back to applicant page
    const navigate = useNavigate();

    //Dummy data to be replaced with api
    const applicant = {
        campusID: campusID || "MLKRAN020",
        name: "Ranjeet",
        surname: "Ndlovu",
        email: "ranjeetn@gmail.com",
        citizenship: "South African",
        academicPlan: "SH001CSC05",

        status: "Under Review",

        csc2001f: 76,
        csc2002s: 80,
        csc3002f: 60,
        csc3003s: 79,

        average: 78,

        transcript: "Transcript.pdf",
        motivation: "xxxx",

        decision: "Pending"

    };

    //Committee members' votes and dummy "accept/reject"
    const [member1, setMember1] = useState("Accept");
    const [member2, setMember2] = useState("Accept");
    const [member3, setMember3] = useState("Reject")

    //Final decision made
    const [decision, setDecision] = useState("Pending")

    //Calculation for accept votes
    const acceptV = [
        member1, member2, member3
    ].filter(vote => vote === "Accept").length;

    //Calculation for reject votes
    const rejectV = [
        member1, member2, member3
    ].filter(vote => vote === "Reject").length;

    //Calculate committee results
    let committeeResults = "Pending";
    if (acceptV >= 2) {
       committeeResults = "Accept";
    } 
    else if (rejectV >= 2) {
        committeeResults = "Reject";
    }

    //Save final decision
    function handleDecision(newDecision: string) {
        setDecision(newDecision);
        alert('Decision made for ${applicant.name} ${applicant.surname}: $(newDecision)')
    }

    return (
        <div className="app">
<<<<<<< HEAD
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
=======
            {/* Sidebar */}
            <Sidebar role={role} active="applicants" />
>>>>>>> 12f0298 (updated role-based access)

            {/* Main section */}
            <main className="main">

                {/*Button to go to applicants page */}
                <button 
                    className="back-button"
                    onClick={() => navigate("/applicants")} 
                >
                     Back to Applicants
                </button>
                
                    {/*Applicant header section*/}
                    <div className="applicant-header">

                        <h1>Applicant Details</h1>

                        <h2>{applicant.name} {applicant.surname}</h2>

                        <p className="applicant-id-large">
                            Campus ID:{applicant.campusID}
                        </p>
                        
                    </div>

                    {/*Personal information*/}
                    <div className="details-card">

                        <h2>Personal information</h2>

                        <div className="information-grid">
                            <div>
                                <span className="info-label">
                                    Email: 
                                </span> 

                                <span className="info-value">
                                    {applicant.email}
                                </span>

                                <span className="info-label">
                                    Citizenship:
                                </span> 

                                <span className="info-value">
                                    {applicant.citizenship}
                                </span>
                            </div>
                        </div>
                    </div>

                     {/*Application */}   
                    <div className="details-card">

                        <h2>Application</h2>

                        <div className="information-grid">  

                            <span className="info-label">
                                    Academic plan:
                                </span> 

                            <span className="info-value">
                                {applicant.academicPlan}
                            </span>      

                            <span className="info-label">
                                    Status:
                                </span> 

                            <span className="info-value">
                                {applicant.status}
                            </span>    
        
                        </div>
                    </div>
                    {/*Marks */}
                    <div className="details-card">

                            <h2>Academic results</h2>

                                <div className="information-grid"> 
                                <span className="info-label">
                                        CSC2001F
                                    </span> 

                                <span className="info-value">
                                    {applicant.csc2001f}
                                </span>
                            
                            
                                <span className="info-label">
                                        CSC2002S
                                    </span> 

                                <span className="info-value">
                                    {applicant.csc2002s}
                                </span>
                            
                            
                                <span className="info-label">
                                        CSC3002F
                                    </span> 

                                <span className="info-value">
                                    {applicant.csc3002f}
                                </span>
                            
                                <span className="info-label">
                                        CSC300S
                                    </span> 

                                <span className="info-value">
                                    {applicant.csc3003s}%
                                </span>
                            
                                <span className="info-value">
                                    Average
                                </span>

                                <span className="info-value">
                                    {applicant.average}%
                                </span>
                                
                           
                        </div>
                    </div>

                    {/*Documents */}
                    <div className="details-card">

                        <h2>Documents</h2>

                        <div className="document-list">

                            <div className="document-item">
                                <span className="info-label">
                                        Transcript:
                                    </span> 

                                <p>{applicant.transcript}</p>
                            </div>
 
                            <button className="secondary-button">
                                View
                            </button>

                            <div className="document-item">
                                <span className="info-label">
                                        Motivation:
                                </span>

                                <p>{applicant.motivation}</p>  
                                <p></p>
                            </div>

                            

                        </div>
                    </div>

                    {/*Review */}
                    <div className="details-card ">
                        <h3>Applicant Review</h3>

                            <p className="review-description">Review the applicant's academic results</p>
                            
                            <div className="review-average">
                                <span> Average </span>
                                <span>{applicant.average}%</span>
                            </div>

                           <h3>Committee Votes</h3>

                            <div className="vote-grid">
                                <div className="vote-member">
                                    <label>Member 1: </label>

                        {userCanVote ? (
                            
                                    <select
                                        value={member1}
                                        onChange={(e) =>
                                            setMember1(e.target.value)
                                        }
                                    >
                                        <option value="Accept">
                                            Accept
                                        </option>

                                        <option value="Reject">
                                            Reject
                                        </option>
                                    </select>  
                        ): (<span>{member1}</span> )}   
                                </div>
                        
                                <div className="vote-member">
                                    <label>Member 2:</label>
                        {userCanVote ? (
                                    <select
                                        value={member2}
                                        onChange={(e) =>
                                            setMember2(e.target.value)
                                        }
                                    >
                                        <option value="Accept">
                                            Accept
                                        </option>

                                        <option value="Reject">
                                            Reject
                                        </option>
                                    </select>   
                        ) : (<span>{member2}</span> )}              
                                </div>

                                <div className="vote-member">
                                    <label>Member 3: </label>
                        {userCanVote ? (
                                    <select
                                        value={member3}
                                        onChange={(e) =>
                                            setMember3(e.target.value)
                                        }
                                    >
                                        <option value="Accept">
                                            Accept
                                        </option>

                                        <option value="Reject">
                                            Reject
                                        </option>
                                    </select>  
                        ) : (<span>{member3}</span> )}      
                                </div>
                            </div>
                    </div>
                    
                    {/*Voting results */}
                    <div className="committee-results">
                        
                        <span>Result:</span>

                        <span className={
                            committeeResults === "Accept"
                                    ? "result-accept"
                                    : committeeResults === "Reject"
                                    ? "result-reject"
                                    : ""
                            }
                        >
                            {acceptV} / 3 → {committeeResults.toUpperCase()}
                        </span> 
                    </div>

                     {/*Final decion */}                       
                    <div className="details-card decision-card">
                        <h2>Admission Decision</h2>

                        <p>
                            Current decision:
                        </p>

                        <span className="decision-status">
                            {decision}
                        </span>
                    {userCanDecide && (
                        <div className="decision-buttons">
                            
                            <button
                                className="decision-button"
                                onClick={() =>
                                    handleDecision("Conditional Offer")
                                }
                            >
                                Conditional Offer
                            </button>

                            <button
                                className="decision-button"
                                onClick={() =>
                                    handleDecision("Firm Offer")
                                }
                            >
                                Firm Offer
                            </button>

                            <button
                                className="decision-button reject-button"
                                onClick={() =>
                                    handleDecision("Deny: Not competitive")
                                }
                            >
                                Reject
                            </button>

                        </div>
                    )}
                </div>
               
            </main>    
        </div>
        
    )

}

export default ApplicantDetails;