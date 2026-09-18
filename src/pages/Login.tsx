import { useState } from "react";
import { useNavigate } from "react-router-dom";
import "../index.css";
import type { Role } from "../types";
// CHANGED: now also imports ApiError, so a genuine 401 can be told apart
// from a backend that simply isn't reachable — see the catch block below.
import { login, ApiError } from "../api/client";

interface LoginProps {
  onLogin: (role: Role) => void;
}

// CHANGED (earlier): this file previously ran a "hybrid" login — three
// hardcoded mock email/password checks, where only the admin path also
// quietly made a real backend call behind the scenes. That hack existed
// because only one real user account (admin) existed in the database at the
// time. Now that convener and committee_member accounts genuinely exist,
// this is a single, real login() call for every role — no mock branches, no
// hardcoded credentials.
//
// REMOVED (earlier): mapBackendRole() is no longer needed. It used to
// translate the backend's role strings ("convener"/"committee_member") into
// the frontend's old, differently-spelled Role type ("convenor"/"committee").
// Role now matches the backend's strings exactly (see types.ts), so
// TokenResponse.role is used directly with no translation step.

function Login({ onLogin }: LoginProps) {
  // CHANGED (earlier): "email" -> "username" throughout. The backend has
  // always authenticated by username, not email (see
  // user_service.authenticate_user) — the old form only said "Email"
  // because the three hardcoded mock credentials happened to look like
  // email addresses. That was never a real backend requirement.
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const navigate = useNavigate();

  async function handleLogin() {
    setError("");

    // ADDED: guard against submitting an empty form. Without this, blank
    // fields produce a 401 from the backend and the user is told their
    // credentials are wrong — when really they just haven't typed anything.
    // Cheaper and clearer to catch it here than to round-trip to the server.
    if (!username.trim() || !password) {
      setError("Please enter both a username and a password.");
      return;
    }

    setIsSubmitting(true);

    try {
      // One real call for every role — no per-role branches.
      const result = await login({ username: username.trim(), password });
      // result.role is used as-is; Role's string values match what the
      // backend returns (see types.ts).
      onLogin(result.role as Role);
      // CHANGED: replace, so the login screen isn't left behind in history.
      // Otherwise Back from the dashboard returns to a filled-in login form,
      // and Back again from there could re-enter the app.
      navigate("/dashboard", { replace: true });
    } catch (err) {
      console.error(err);
      // CHANGED: previously this catch showed "Incorrect username or
      // password" for EVERY failure — including failures that had nothing
      // to do with credentials. A backend that isn't running throws a fetch
      // error, not a 401, and reporting that as bad credentials sends
      // whoever hits it off investigating passwords and database rows
      // instead of checking whether the server is up. (This cost real
      // debugging time during development.)
      //
      // ApiError carries the actual HTTP status (see api/client.ts), so the
      // three cases can now be distinguished:
      //   - 401        -> genuinely wrong credentials
      //   - other 4xx/5xx -> the backend responded, but something else is wrong
      //   - not an ApiError at all -> the request never reached the backend
      if (err instanceof ApiError) {
        if (err.status === 401) {
          setError("Incorrect username or password.");
        } else if (err.status === 403) {
          // The backend returns 403 specifically for a deactivated account
          // (see auth.py) — worth surfacing distinctly, since retyping the
          // password will never fix it.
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

        <label>Username</label>
        <input
          type="text"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          placeholder="Enter your username"
          // ADDED: Enter submits from the username field too, not just from
          // the password field. Tabbing to password first was an unnecessary
          // step for anyone who types their username and hits Enter.
          onKeyDown={(e) => {
            if (e.key === "Enter") handleLogin();
          }}
          // ADDED: prevents the browser autocapitalising the first letter on
          // mobile/touch keyboards. Usernames are case-sensitive on the
          // backend, so "Admin" would fail where "admin" succeeds.
          autoCapitalize="none"
          autoCorrect="off"
          disabled={isSubmitting}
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
