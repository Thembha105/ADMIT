import { useState, useEffect } from "react";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
import { apiFetch, ApiError } from "../api/client";

interface DashboardProps {
  role: Role;
}

interface ProgramStats {
  total: number;
  internal: number;
  external: number;
  applied: number;
  reviewed: number;
  ready_to_register: number;
  under_review: number;
  conditional_offers: number;
  firm_offers: number;
  rejected: number;
  no_decision_yet: number;
}

interface Program {
  id: number;
  name: string;
  code: string;
}

// One number on the dashboard. Shows "-" while loading, so a count that
// hasn't arrived yet isn't mistaken for a real zero. (CHANGED: moved out of
// Dashboard so it isn't re-created on every render.)
function StatCard({ label, value }: { label: string; value: number | null }) {
  return (
    <div className="dashboard-card">
      <p className="dashboard-label">{label}</p>
      <p className="dashboard-value">{value !== null ? value : "-"}</p>
    </div>
  );
}

function Dashboard({ role }: DashboardProps) {
  // Stats start as null (shown as "-") until GET /api/stats/program/{id} answers
  const [stats, setStats] = useState<ProgramStats | null>(null);
  const [programName, setProgramName] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        // Stats are scoped per programme, so the programme has to be resolved first. 
        const programs = await apiFetch<Program[]>("/programs/");
        if (cancelled) return;

        if (programs.length === 0) {
          setLoadError("No programme found. Create a programme to see statistics.");
          setLoading(false);
          return;
        }

        setProgramName(`${programs[0].name} (${programs[0].code})`);

        const data = await apiFetch<ProgramStats>(`/stats/program/${programs[0].id}`);
        if (cancelled) return;

        setStats(data);
      } catch (err) {
        if (cancelled) return;
        setLoadError(
          err instanceof ApiError
            ? err.message
            : "Could not load statistics. Is the backend running?"
        );
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    load();
    // Prevents setting state after unmount if the user navigates away mid-request.
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="app">
      <Sidebar role={role} active="dashboard" />

      <main className="main">
        <h1>Dashboard</h1>

        <p className="page-subtitle">
          {loading
            ? "Loading statistics..."
            : programName
            ? `Overview of current admissions - ${programName}`
            : "Overview of current admissions"}
        </p>

        {/* Shown if the stats can't be loaded */}
        {loadError && <div className="error-message">{loadError}</div>}

        <div className="dashboard-grid">
          <StatCard label="Total Applicants" value={stats?.total ?? null} />
          <StatCard label="Internal (CSC05)" value={stats?.internal ?? null} />
          <StatCard label="External (CSC06)" value={stats?.external ?? null} />

          <StatCard label="Reviewed (Committee only)" value={stats?.reviewed ?? null} />
         
          <StatCard label="Under Committee Review" value={stats?.under_review ?? null} />
          <StatCard label="Conditional Offers" value={stats?.conditional_offers ?? null} />
          <StatCard label="Firm Offers" value={stats?.firm_offers ?? null} />
          <StatCard label="Rejected" value={stats?.rejected ?? null} />
        </div>
      </main>
    </div>
  );
}

export default Dashboard;