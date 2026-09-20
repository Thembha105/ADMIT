import { useState } from "react";
import { Routes, Route, Navigate } from "react-router-dom";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Applicants from "./pages/Applicants";
import ApplicantDetails from "./pages/ApplicantDetails";
import ASRImport from "./pages/ASRImport";
import Decisions from "./pages/Decisions";
import Criteria from "./pages/Criteria";
import Marks from "./pages/Marks";
import type { Role } from "./types";
import { getStoredRole, isLoggedIn } from "./api/client";

interface ProtectedRouteProps {
    role: Role | null;
    allowedRoles?: Role[];
    children: React.ReactNode;
}

function ProtectedRoute({ role, allowedRoles, children }: ProtectedRouteProps) {
    //it swaps the protected entry out of history rather than stacking another one, so Back doesn't bring you back in after logging out.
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
          
          {/* Marks - enter marks directly (admin, convener, committee_member) */}
          <Route path="/marks" element={<ProtectedRoute role={role} allowedRoles={["admin", "convener", "committee_member"]}>
                                                 <Marks role={role as Role}/> 
                                            </ProtectedRoute>} />

          {/* ASR Import - Admin only */}
          <Route path="/asr-import" element={<ProtectedRoute role={role} allowedRoles={["admin"]}>
                                                 <ASRImport role={role as Role}/> 
                                            </ProtectedRoute>} /> 
          
          {/* Criteria - All authenticated users can view, but convener can edit */}
          <Route path="/criteria" element={<ProtectedRoute role={role}>
                                                 <Criteria role={role as Role}/> 
                                            </ProtectedRoute>} />
          {/* Decisions - Admin, convener, and committee_member can access, only admin can export */}
          <Route path="/decisions" element={<ProtectedRoute role={role} allowedRoles={["admin", "convener", "committee_member"]}>
                                                 <Decisions role={role as Role}/> 
                                            </ProtectedRoute>} />
        </Routes>
    );
}

export default App;