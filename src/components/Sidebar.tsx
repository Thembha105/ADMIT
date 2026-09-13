import { NavLink } from "react-router-dom";
import type { Role } from "../types";

interface SidebarProps {
    role: Role;
    active: string;
}

function Sidebar({ role, active }: SidebarProps) {
    
    // Helper for link styling
    function linkClass(name: string): string {
        return active === name ? "sidebar-item active" : "sidebar-item";
    }

    return (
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

            {/* Criteria - all roles can view (convener can edit) */}
            <NavLink to="/criteria" className={linkClass("criteria")}>
                Criteria
            </NavLink>

            {/* ASR Import - admin only */}
            {role === "admin" && (
                <NavLink to="/asr-import" className={linkClass("asr-import")}>
                    ASR Import
                </NavLink>
            )}

            {/* CHANGED: "convenor" -> "convener", "committee" -> "committee_member" */}
            {/* Decisions - admin, convener, committee_member */}
            {(role === "admin" || role === "convener" || role === "committee_member") && (
                <NavLink to="/decisions" className={linkClass("decisions")}>
                    Decisions
                </NavLink>
            )}

            {/* Logout */}
            <NavLink to="/" className="sidebar-item">
                Logout
            </NavLink>
        </aside>
    );
}

export default Sidebar;