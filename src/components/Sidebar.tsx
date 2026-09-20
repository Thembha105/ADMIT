import { useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import type { Role } from "../types";
import { canImportASR, canViewDecisions } from "../types";
import "../index.css";
import { logout } from "../api/client";

interface SidebarProps {
    role: Role;
    active: string;
}

function Sidebar({ role, active }: SidebarProps) {
    const [showLogoutConfirm, setShowLogoutConfirm] = useState(false);
    const navigate = useNavigate();

    // Helper for link styling
    function linkClass(name: string): string {
        return active === name ? "sidebar-item active" : "sidebar-item";
    }

    
    // The dialog closes, the session is discarded 
    function handleLogout() {
        setShowLogoutConfirm(false);
        logout();
        navigate("/", { replace: true });
    }

    return (
        <>
        <aside className="sidebar">
            <h2>ADMIT</h2>

            {/* Dashboard - all roles */}
            <NavLink to="/dashboard" className={linkClass("dashboard")}>
                Dashboard
            </NavLink>

            {/* Applicants - all roles */}
            <NavLink to="/applicants" className={linkClass("applicants")}>
                Applicants
            </NavLink>

            {/* Marks - enter marks directly (admin, convener, committee_member) */}
            <NavLink to="/marks" className={linkClass("marks")}>
                Marks
            </NavLink>

            {/* Criteria - all roles can view (convener can edit) */}
            <NavLink to="/criteria" className={linkClass("criteria")}>
                Criteria
            </NavLink>

            {/* ASR Import - admin only */}
            {canImportASR(role) && (
                <NavLink to="/asr-import" className={linkClass("asr-import")}>
                    ASR Import
                </NavLink>
            )}

            {/* Decisions - admin, convener, committee_member */}
            {canViewDecisions(role) && (
                <NavLink to="/decisions" className={linkClass("decisions")}>
                    Decisions
                </NavLink>
            )}

            {/* Logged-in user */}
            <div className="sidebar-user">
                <i className="fas fa-user-circle user-icon"></i>

                <div className="user-details">
                    <div className="user-name-row">
                        <div className="sidebar-user-name">
                            {role === "admin"
                                ? "Administrator"
                                : role === "convener"
                                ? "Programme Convener"
                                : "Committee Member"}
                        </div>
                    </div>
                </div>
            </div>

            {/* Logout which is a button, not a link: it performs an action
                (discarding the session)  */}
            <button
                type="button"
                className="sidebar-item logout-btn"
                onClick={() => setShowLogoutConfirm(true)}
            >
                Logout
            </button>
        </aside>

        {showLogoutConfirm && (
                <div className="modal-overlay">
                    <div className="modal-content">
                        <h3>Confirm Logout</h3>

                        <p>Are you sure you want to log out?</p>

                        <div className="modal-actions">
                            <button
                                type="button"
                                className="btn-cancel"
                                onClick={() => setShowLogoutConfirm(false)}
                            >
                                Cancel
                            </button>

                            <button
                                type="button"
                                className="btn-confirm"
                                onClick={handleLogout}
                            >
                                Logout
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </>
    );
}



export default Sidebar;
