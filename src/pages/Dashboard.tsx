import React, {useState, useEffect} from "react";
import { NavLink } from "react-router-dom";
import "../index.css";


function Dashboard() {

    //stats on current applicants etc displayed on dashboard
   const[stats, setStats] = useState({
        total: 0,
        internal: 0,
        external: 0,
        reviewed: 0,
        pending: 0,
        conditionalOffers:0,
        firmOffers: 0,
        rejected: 0

    });

    //temp dummy data before backend replaces it with actual imported data
    useEffect(() => {
        setStats({
            total: 142,
            internal: 99,
            external: 43,
            reviewed: 66,
            pending: 66,
            conditionalOffers:0,
            firmOffers: 0,
            rejected: 0
        });
    }, []);


    return (
     <div className="app">

            {/*sidebar area*/}
            {/*Nav instead of div allows for navigation to different pages*/}
            <aside className="sidebar"> 
            
                <h2>ADMIT</h2>

                <NavLink to="/dashboard" className="sidebar-item active">
                    Dashboard
                </NavLink>

                <NavLink to="/applicants" className="sidebar-item">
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

                <NavLink to="/" className="sidebar-item" >
                    Logout
                </NavLink>
            </aside>

            {/*Main content that is displayed on dashboard*/}
            <main className="Main">

                <h1>Dashboard</h1>

        
                <p className="page-subtitle">Overview of current admissions stats</p>

                {/*Actual stats displayed on dashboard*/}
                <div className="dashboard-grid">

                    <div className="dashboard-card">
                        <p className="dashboard-label">Total Applicants</p>
                        <p className="dashboard-value">{stats.total}</p>
                    </div>

                    <div className="dashboard-card">
                        <p className="dashboard-label">Internal Applicants</p>
                        <p className="dashboard-value">{stats.internal}</p>
                    </div>

                    {/* Will be out of scope for initial prototype
                    <div className="dashboard-card">
                        <p className="dashboard-label">External Applicants</p>
                        <p className="dashboard-value">{stats.external}</p>
                    </div>
                    */}
                    
                    <div className="dashboard-card">
                        <p className="dashboard-label">Reviewed Applications</p>
                        <p className="dashboard-value">{stats.reviewed}</p>
                    </div>

                    <div className="dashboard-card">
                        <p className="dashboard-label">Pending Review Applications</p>
                        <p className="dashboard-value">{stats.pending}</p>
                    </div>

                    <div className="dashboard-card">
                        <p className="dashboard-label">Conditional Offers</p>
                        <p className="dashboard-value">{stats.conditionalOffers}</p>
                    </div>

                    <div className="dashboard-card">
                        <p className="dashboard-label">Firm Offers</p>
                        <p className="dashboard-value">{stats.firmOffers}</p>
                    </div>

                    <div className="dashboard-card">
                        <p className="dashboard-label">Rejected Applications</p>
                        <p className="dashboard-value">{stats.rejected}</p>
                    </div>
                </div>
                

                
            </main>
        </div>
   );
}

export default Dashboard;