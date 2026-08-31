import { NavLink } from "react-router-dom";
import type { Role } from "../types";


interface SidebarProps {
    role: Role;
    active: string;
}

function Sidebar({ role, active }: SidebarProps) {

    // Small helper so we don't repeat this ternary 5 times below.
    function linkClass(name: string): string {
        return active === name ? "sidebar-item active" : "sidebar-item";
    }

    return (
        <aside className="sidebar">
            <h2>ADMIT</h2>

            <NavLink to="/dashboard" className={linkClass("dashboard")}>
                Dashboard
            </NavLink>

            <NavLink to="/applicants" className={linkClass("applicants")}>
                Applicants
            </NavLink>

            {/* This is the actual role-based access*/}
            {role === "admin" && (
                <NavLink to="/asr-import" className={linkClass("asr-import")}>
                    ASR Import
                </NavLink>
            )}

            <NavLink to="/decisions" className={linkClass("decisions")}>
                Decisions
            </NavLink>

            <NavLink to="/" className="sidebar-item">
                Logout
            </NavLink>
        </aside>
    );
}

export default Sidebar;