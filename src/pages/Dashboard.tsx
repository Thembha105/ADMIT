import { useState, useEffect } from "react";
import "../index.css";
import Sidebar from "../components/Sidebar";
import type { Role } from "../types";
// ADDED: shared API client, same one Login/ASRImport/Applicants use.
import { apiFetch, ApiError } from "../api/client";

interface DashboardProps {
  role: Role;
}

// ADDED: matches GET /api/stats/program/{id} exactly.
//
// CHANGED from the old mock shape: `pending` was ambiguous (the label said
// "Pending Review Applications" but nothing defined what that meant against
// the real schema), so it's now split into the backend's three actual
// application statuses — applied / reviewed / decision_pending. Two fields
// the mock didn't have are included because they're genuinely useful:
// `under_review` (a real DecisionStatus the mock ignored entirely) and
// `no_decision_yet` (how much work is left, which isn't derivable from the
// other counts without assuming they're mutually exclusive).
interface ProgramStats {
  total: number;
  internal: number;
  external: number;
  applied: number;
  reviewed: number;
  decision_pending: number;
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

function Dashboard({ role }: DashboardProps) {
  // CHANGED: was a hardcoded stats object with fake numbers (total: 142,
  // internal: 99, ...) set by a useEffect that never called anything. Now
  // starts null and is populated from the real backend.
  const [stats, setStats] = useState<ProgramStats | null>(null);
  const [programName, setProgramName] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        // ADDED: stats are scoped per programme, so the programme has to be
        // resolved first. Same pattern as ASRImport/Applicants — fetch the
        // real list and use the first, rather than hardcoding program_id = 1.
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

  // ADDED: small helper so every card renders the same way, and so a card
  // can't silently show 0 while data is still loading (which would look
  // like a real zero rather than "not loaded yet").
  function StatCard({ label, value }: { label: string; value: number | null }) {
    return (
      <div className="dashboard-card">
        <p className="dashboard-label">{label}</p>
        <p className="dashboard-value">{value !== null ? value : "—"}</p>
      </div>
    );
  }

  return (
    <div className="app">
      <Sidebar role={role} active="dashboard" />

      <main className="main">
        <h1>Dashboard</h1>

        {/* CHANGED: subtitle now names the real programme the numbers belong
            to, instead of a generic line — with more than one programme this
            page would otherwise be ambiguous about what it's counting. */}
        <p className="page-subtitle">
          {loading
            ? "Loading statistics..."
            : programName
            ? `Overview of current admissions — ${programName}`
            : "Overview of current admissions"}
        </p>

        {/* ADDED: real error surface. The mock version couldn't fail so it
            had no error state at all. */}
        {loadError && <div className="error-message">{loadError}</div>}

        <div className="dashboard-grid">
          <StatCard label="Total Applicants" value={stats?.total ?? null} />
          <StatCard label="Internal (CSC05)" value={stats?.internal ?? null} />
          <StatCard label="External (CSC06)" value={stats?.external ?? null} />

          {/* CHANGED: the mock's single ambiguous "Pending Review" card is
              now the backend's three real application statuses. */}
          <StatCard label="Applied" value={stats?.applied ?? null} />
          <StatCard label="Reviewed" value={stats?.reviewed ?? null} />
          <StatCard label="Decision Pending" value={stats?.decision_pending ?? null} />

          {/* ADDED: under_review is a real DecisionStatus the mock omitted —
              it's the committee-review zone between the accept and reject
              thresholds, so leaving it out would hide exactly the applicants
              needing the most attention. */}
          <StatCard label="Under Committee Review" value={stats?.under_review ?? null} />
          <StatCard label="Conditional Offers" value={stats?.conditional_offers ?? null} />
          <StatCard label="Firm Offers" value={stats?.firm_offers ?? null} />
          <StatCard label="Rejected" value={stats?.rejected ?? null} />

          {/* ADDED: the most actionable number on the page — how many
              applications still have no decision recorded at all. */}
          <StatCard label="No Decision Yet" value={stats?.no_decision_yet ?? null} />
        </div>
      </main>
    </div>
  );
}

export default Dashboard;