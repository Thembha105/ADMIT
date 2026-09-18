import { NavLink, useNavigate } from "react-router-dom";
import type { Role } from "../types";
// ADDED: logout has to actually discard the session, not just navigate away.
import { logout } from "../api/client";

interface SidebarProps {
    role: Role;
    active: string;
}

function Sidebar({ role, active }: SidebarProps) {
    const navigate = useNavigate();

    // Helper for link styling
    function linkClass(name: string): string {
        return active === name ? "sidebar-item active" : "sidebar-item";
    }

    // ADDED: a real logout.
    //
    // This used to be a plain <NavLink to="/">, which only changed the URL —
    // the JWT stayed in localStorage, so the user was never actually signed
    // out. Anyone could press Back, or type /dashboard, and carry straight on
    // with a live token that the API still honoured.
    //
    // navigate(..., { replace: true }) puts the login screen IN PLACE OF the
    // page being left, so Back doesn't return to it.
    function handleLogout() {
        logout();
        navigate("/", { replace: true });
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

            {/* Logout — a button, not a link: it performs an action
                (discarding the session) rather than navigating to a page. */}
            <button type="button" className="sidebar-item" onClick={handleLogout}>
                Logout
            </button>
        </aside>
    );
}

export default Sidebar;