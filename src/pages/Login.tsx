import { useState } from "react";
import { useNavigate } from "react-router-dom";
import "../index.css";
import type { Role } from "../types";
import { login, ApiError } from "../api/client";
//A genuine 401 can be told apart from a backend that simply isn't reachable  see the catch block below.

interface LoginProps {
  onLogin: (role: Role) => void;
}

// Role now matches the backend's strings exactly
// Then TokenResponse.role is used directly with no translation step.

function Login({ onLogin }: LoginProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const navigate = useNavigate();

  async function handleLogin() {
    setError("");

    /* guard against submitting an empty form. Without this, blank
     fields produce a 401 from the backend and the user is told their
     credentials are wrong when really they just haven't typed anything.
     Cheaper and clearer to catch it here than to round-trip to the server.*/
    if (!username.trim() || !password) {
      setError("Please enter both a username and a password.");
      return;
    }

    setIsSubmitting(true);

    try {
      const result = await login({ username: username.trim(), password })
      onLogin(result.role as Role);
      /*replace, so the login screen isn't left behind in history for browser back button*/
      navigate("/dashboard", { replace: true });
    } catch (err) {
      console.error(err);
      
      
      /* ApiError carries the actual HTTP status (see api/client.ts), so the
       three cases can now be distinguished:
        - 401        = genuinely wrong credentials
        - other 4xx/5xx = the backend responded, but something else is wrong
        - not an ApiError at all = the request never reached the backend*/
      if (err instanceof ApiError) {
        if (err.status === 401) {
          setError("Incorrect username or password.");
        } else if (err.status === 403) {
          setError("This account is inactive. Contact an administrator.");
        } else {
          setError(`Login failed (${err.status}). ${err.message}`);
        }
      } else {
        setError("Could not reach the server. Is the backend running?");
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="login-page">
      <div className="login-box">
        <h1>Admit</h1>
        <p>Postgraduate Admissions Management System</p>

        <label htmlFor="login-username">Username</label>
        <input
          id="login-username"
          type="text"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          placeholder="Enter your username"
          onKeyDown={(e) => {
            if (e.key === "Enter") handleLogin();
          }}
          // prevents the browser autocapitalising the first letter on mobile/touch keyboards.
          autoCapitalize="none"
          autoCorrect="off"
          disabled={isSubmitting}
        />

        <label htmlFor="login-password">Password</label>
        <input
          id="login-password"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Enter your password"
          onKeyDown={(e) => {
            if (e.key === "Enter") handleLogin();
          }}
          disabled={isSubmitting}
        />

        {error && <p className="login-error">{error}</p>}

        <button onClick={handleLogin} disabled={isSubmitting}>
          {isSubmitting ? "Signing in..." : "Sign in"}
        </button>
      </div>
    </div>
  );
}

export default Login;
