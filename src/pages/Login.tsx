import { useState } from "react";
import { useNavigate } from "react-router-dom";
import "../index.css";
import type { Role } from "../types";
import { login } from "../api/client";

interface LoginProps {
  onLogin: (role: Role) => void;
}

// ─────────────────────────────────────────────────────────────────
// TEMPORARY, DEMO-ONLY HYBRID LOGIN
//
// Only the ASR Import page is wired to the real backend right now —
// everything else (Applicants, Decisions, Criteria, Dashboard,
// ApplicantDetails) still runs on mock data and doesn't call the API
// at all. So for tonight/tomorrow's demo, this keeps the familiar
// three mock logins working exactly as before, EXCEPT for the admin
// path: that one also quietly logs in against the real backend behind
// the scenes, so a real JWT gets stored and ASR Import (which requires
// a real token) keeps working.
//
// Convener and committee logins stay pure mock — no real backend call —
// since nothing they currently see needs one yet.
//
// WHEN TO REMOVE THIS HACK: once more pages are wired to the real
// backend (and real convener/committee accounts exist), this should
// go back to being a single real login() call for all three roles,
// the way it was earlier in this session — see git history /
// FRONTEND_CHANGES_SINCE_MERGE.md for that version.
// ─────────────────────────────────────────────────────────────────

function Login({ onLogin }: LoginProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const navigate = useNavigate();

  async function handleLogin() {
    setError("");
    setIsSubmitting(true);

    try {
      if (email =="admin@admit.com" && password == "admin123") {
        // Admin path: also authenticate for real, so a genuine JWT is
        // stored in localStorage and ASR Import's apiUpload() call
        // won't 401. The mock credentials above are just the familiar
        // demo trigger — the real credentials below are what actually
        // goes to the backend.
        //
        // NOTE: these must match a real seeded admin account. If the
        // seeded admin's username/password ever changes, update here too.
        await login({ username: "admin", password: "ChangeMe123!" });

        onLogin("admin");
        navigate("/dashboard");
        return;
      }

      if (email == "convenor@admit.com" && password == "convenor123") {
        // Pure mock — no real backend call. Nothing this role currently
        // sees is wired to the API yet.
        onLogin("convenor");
        navigate("/dashboard");
        return;
      }

      if (email == "committee@admit.com" && password == "committee123") {
        // Pure mock — same reasoning as convenor above.
        onLogin("committee");
        navigate("/dashboard");
        return;
      }

      setError("Incorrect email or password");
    } catch (err) {
      // This only fires if the admin path's real backend call fails —
      // e.g. backend isn't running, or the seeded admin's real password
      // was changed without updating it here.
      console.error(err);
      setError(
        "Admin login failed to reach the backend. Is the server running?"
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="login-page">
      <div className="login-box">
        <h1>Admit</h1>
        <p>Postgraduate Admissions Management System</p>

        <label>Email</label>
        <input
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="Enter your email"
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
