import  {useState} from "react";
import { useNavigate } from "react-router-dom";
import "../index.css";



function Login() {
    const[email, setEmail] = useState("");
    const[password, setPassword] = useState("");

    const navigate = useNavigate();

    function handleLogin() {
        //Dummy email and password to show login process
        if (email === "admin@admit.com" && password === "admin123") {
            navigate("/dashboard");
        } else {
            alert("Incorrect email or password");
        }

    }
    
    function processLogin() {
        console.log("Email:", email)
        console.log("Password:", password)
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