import { useState } from "react";
import { useNavigate } from "react-router-dom";
import "../index.css";
import type { Role } from "../types";
import { login } from "../api/client";

interface LoginProps {
  onLogin: (role: Role) => void;
}

// CHANGED: this file previously ran a "hybrid" login — three hardcoded mock
// email/password checks, where only the admin path also quietly made a real
// backend call behind the scenes (see git history / FRONTEND_CHANGES_SINCE_MERGE.md
// for that earlier version). That hack existed because only one real user
// account (admin) existed in the database at the time. Now that convener
// and committee_member accounts genuinely exist, this goes back to being a
// single, real login() call for every role — no mock branches, no
// hardcoded credentials.
//
// REMOVED: mapBackendRole() is no longer needed. It used to translate the
// backend's role strings ("convener"/"committee_member") into the frontend's
// old, differently-spelled Role type ("convenor"/"committee"). Role now
// matches the backend's strings exactly (see types.ts), so the backend's
// TokenResponse.role can be used directly with no translation step.

function Login({ onLogin }: LoginProps) {
  // CHANGED: "email" -> "username" throughout this component. The backend
  // has always authenticated by username, not email (see
  // user_service.authenticate_user's own docstring) — the old form only
  // said "Email" because the three hardcoded mock credentials happened to
  // look like email addresses. That was never a real backend requirement.
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const navigate = useNavigate();

  async function handleLogin() {
    setError("");
    setIsSubmitting(true);

    try {
      // CHANGED: one real call for every role — no more per-role branches.
      const result = await login({ username, password });
      // CHANGED: result.role is used as-is. No mapping function needed now
      // that Role's string values match what the backend actually returns.
      onLogin(result.role as Role);
      navigate("/dashboard");
    } catch (err) {
      console.error(err);
      setError("Incorrect username or password");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="login-page">
      <div className="login-box">
        <h1>Admit</h1>
        <p>Postgraduate Admissions Management System</p>

        <label>Username</label>
        <input
          type="text"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          placeholder="Enter your username"
        />

        <label>Password</label>
        <input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Enter your password"
          onKeyDown={(e) => {
            if (e.key === "Enter") handleLogin();
          }}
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