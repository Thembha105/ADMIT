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

interface ProtectedRouteProps {
    role: Role | null;
    allowedRoles?: Role[];
    children: React.ReactNode;
}

function ProtectedRoute({ role, allowedRoles, children }: ProtectedRouteProps) {
    if (!role) {
        return <Navigate to="/" replace />;
    }
    if (allowedRoles && !allowedRoles.includes(role)) {
        return <Navigate to="/dashboard" replace />;
    }
    return <>{children}</>;
}

function App() {
    const [role, setRole] = useState<Role | null>(null);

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