import  {useState} from "react";
import { useNavigate } from "react-router-dom";
import "../index.css";
import type { Role } from "../types";


interface LoginProps {
    onLogin: (role: Role) => void;
}


function Login({ onLogin }: LoginProps) {
    //variables declared
    const[email, setEmail] = useState("");
    const[password, setPassword] = useState("");

    const navigate = useNavigate();

    
    function handleLogin() {
        let role: Role | null = null;

        //Dummy email and password to show login process for roles
        if (email === "admin@admit.com" && password === "admin123") {
            role = "admin";
            
        }
       
        else if (email === "convenor@admit.com" && password === "convenor123") {
            role="convenor";
        } 

        else if (email === "committee@admit.com" && password === "committee123") {
            role ="committee";
        } 
        
        else {
            alert("Incorrect email or password");
            return;
        }

        //role stored so rest of navigation/app knows user logged in
        onLogin(role);

        //after successful login
        navigate("/dashboard");


    }
  

    return (
        <div className = "login-page">
            <div className = "login-box">
                <h1>Admit</h1>
                <p>Postgraduate Admissions Management System</p>
                <label>Email</label>
                <input 
                    type = "email"
                    value = {email}
                    onChange = {(e) =>setEmail(e.target.value)}
                    placeholder = "Enter your email"
                />
                
                <label>Password</label>
                <input 
                    type = "password"
                    value = {password}
                    onChange = {(e) => setPassword(e.target.value)}
                    placeholder = "Enter your password"
                />

                <button onClick = {handleLogin}>
                    Sign in
                </button>

            </div>
        </div>

    )
}
export default Login;