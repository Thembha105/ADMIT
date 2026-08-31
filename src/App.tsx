
import React, {useState} from "react";
import { Routes, Route } from "react-router-dom";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Applicants from "./pages/Applicants";
import ApplicantDetails from "./pages/ApplicantDetails";
import ASRImport from "./pages/ASRImport";
import Decisions from "./pages/Decisions";
import Criteria from "./pages/Criteria";

function App() {

    return (
        <Routes>
          <Route path="/" element ={<Login/>} />
          <Route path="/dashboard" element ={<Dashboard/>} /> 
          <Route path="/applicants" element ={<Applicants/>} />
          <Route path="/applicants/:campusID" element={<ApplicantDetails />} />
          <Route path="/asr-import" element ={<ASRImport/>} />

          <Route path="/decisions" element ={<Decisions/>}/>
          <Route path="/criteria" element={<Criteria />} />
        </Routes>
    );
   
}

export default App;