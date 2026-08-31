import { useState } from "react";
import { Routes, Route, Navigate } from "react-router-dom";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Applicants from "./pages/Applicants";
import ApplicantDetails from "./pages/ApplicantDetails";
import ASRImport from "./pages/ASRImport";
<<<<<<< HEAD
import Decisions from "./pages/Decisions";
import Criteria from "./pages/Criteria";
=======
import type { Role } from "./types";
//import Decisions from "./pages/Decisions";

<<<<<<< HEAD
>>>>>>> 12f0298 (updated role-based access)

=======
//
>>>>>>> 4dffdf8 (modified app.tsx)
interface ProtectedRouteProps {
    //current users role or no role = no login
    role: Role | null;
    //list of roles permitted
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
<<<<<<< HEAD
          <Route path="/" element ={<Login/>} />
          <Route path="/dashboard" element ={<Dashboard/>} /> 
          <Route path="/applicants" element ={<Applicants/>} />
          <Route path="/applicants/:campusID" element={<ApplicantDetails />} />
          <Route path="/asr-import" element ={<ASRImport/>} />

          <Route path="/decisions" element ={<Decisions/>}/>
          <Route path="/criteria" element={<Criteria />} />
=======
          <Route path="/" element ={<Login onLogin={setRole}/>} />

          <Route path="/dashboard" element ={<ProtectedRoute role={role}>
                                                 <Dashboard role={role as Role}/> 
                                            </ProtectedRoute>} /> 
           <Route path="/applicants" element ={<ProtectedRoute role={role}>
                                                 <Applicants role={role as Role}/> 
                                            </ProtectedRoute>} /> 
           <Route path="/applicants/:campusID" element ={<ProtectedRoute role={role}>
                                                 <ApplicantDetails role={role as Role}/> 
                                            </ProtectedRoute>} />                                 
            <Route path="/asr-import" element ={<ProtectedRoute role={role} allowedRoles={["admin"]}>
                                                 <ASRImport role={role as Role}/> 
                                            </ProtectedRoute>} /> 
            {/*<Route path="/decisions" element ={<Decisions/>}/>*/}
>>>>>>> 12f0298 (updated role-based access)
        </Routes>
    );
   
}

export default App;