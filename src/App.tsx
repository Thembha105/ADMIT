import { useState } from "react";
import { Routes, Route, Navigate } from "react-router-dom";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Applicants from "./pages/Applicants";
import ApplicantDetails from "./pages/ApplicantDetails";
import ASRImport from "./pages/ASRImport";
import Decisions from "./pages/Decisions";
import Criteria from "./pages/Criteria";
import type { Role } from "./types";
import { getStoredRole, isLoggedIn } from "./api/client";

interface ProtectedRouteProps {
    role: Role | null;
    allowedRoles?: Role[];
    children: React.ReactNode;
}

function ProtectedRoute({ role, allowedRoles, children }: ProtectedRouteProps) {
    // CHANGED: the guard now asks whether a TOKEN exists, not merely whether
    // this component still holds a role in memory.
    //
    // That in-memory check is what let the browser Back button return to a
    // page after logging out: logging out didn't reset App's `role` state, so
    // the guard still saw a role and rendered the page. React Router re-runs
    // this on every history move, so reading the token here means a
    // logged-out user is redirected on Back exactly as on a fresh visit —
    // there is no longer any client state that can disagree with "are we
    // actually signed in".
    //
    // `replace` matters too: it swaps the protected entry out of history
    // rather than stacking another one, so Back doesn't ping-pong.
    const signedIn = isLoggedIn();
    const effectiveRole = (role ?? getStoredRole()) as Role | null;

    if (!signedIn || !effectiveRole) {
        return <Navigate to="/" replace />;
    }
    if (allowedRoles && !allowedRoles.includes(effectiveRole)) {
        return <Navigate to="/dashboard" replace />;
    }
    return <>{children}</>;
}

function App() {
    // CHANGED: seeded from storage rather than always starting null, so a
    // page refresh no longer logs out a user whose token is still valid.
    const [role, setRole] = useState<Role | null>(
        () => getStoredRole() as Role | null
    );

    return (
        <Routes>
          <Route path="/" element={<Login onLogin={setRole}/>} />

          {/* Dashboard - All authenticated users */}
          <Route path="/dashboard" element={<ProtectedRoute role={role}>
                                                 <Dashboard role={role as Role}/> 
                                            </ProtectedRoute>} /> 
          
          {/* Applicants - All authenticated users */}
          <Route path="/applicants" element={<ProtectedRoute role={role}>
                                                 <Applicants role={role as Role}/> 
                                            </ProtectedRoute>} /> 
          
          {/* Applicant Details - All authenticated users */}
          <Route path="/applicants/:campusID" element={<ProtectedRoute role={role}>
                                                 <ApplicantDetails role={role as Role}/> 
                                            </ProtectedRoute>} />
          
          {/* ASR Import - Admin only */}
          <Route path="/asr-import" element={<ProtectedRoute role={role} allowedRoles={["admin"]}>
                                                 <ASRImport role={role as Role}/> 
                                            </ProtectedRoute>} /> 
          
          {/* Criteria - All authenticated users can view, but convener can edit */}
          <Route path="/criteria" element={<ProtectedRoute role={role}>
                                                 <Criteria role={role as Role}/> 
                                            </ProtectedRoute>} />
          
          {/* CHANGED: "convenor" -> "convener", "committee" -> "committee_member" —
              matches the real backend role strings, now returned by Login.tsx's
              real login() call for every role, not just admin. */}
          {/* Decisions - Admin, convener, and committee_member can access */}
          <Route path="/decisions" element={<ProtectedRoute role={role} allowedRoles={["admin", "convener", "committee_member"]}>
                                                 <Decisions role={role as Role}/> 
                                            </ProtectedRoute>} />
        </Routes>
    );
}

export default App;