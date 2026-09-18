import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Routes, Route, Navigate, useNavigate } from "react-router-dom";
import { describe, it, expect, beforeEach } from "vitest";
import { useState } from "react";

import Sidebar from "../components/Sidebar";
import { setToken, setStoredRole, isLoggedIn, getStoredRole, getToken } from "../api/client";
import type { Role } from "../types";

/**
 * Covers the logout hole: before this, "Logout" was a plain <NavLink to="/">
 * that changed the URL and nothing else — the JWT stayed in localStorage and
 * the route guard only consulted React state — so the browser Back button
 * walked straight back into the app with a live session.
 *
 * These tests drive the real Sidebar and a guard built the same way App.tsx
 * builds it, then simulate a Back navigation by routing to the protected path
 * again after logout.
 */

// Mirrors ProtectedRoute in App.tsx: authoritative on the token.
function Guard({ role, children }: { role: Role | null; children: React.ReactNode }) {
  const signedIn = isLoggedIn();
  const effectiveRole = (role ?? getStoredRole()) as Role | null;
  if (!signedIn || !effectiveRole) {
    return <Navigate to="/" replace />;
  }
  return <>{children}</>;
}

function LoginScreen() {
  return <h1>Sign in to ADMIT</h1>;
}

function ProtectedPage() {
  return (
    <div>
      <Sidebar role="admin" active="dashboard" />
      <h1>Confidential Applicant Data</h1>
    </div>
  );
}

/**
 * Logging out is a two-step flow: the sidebar button opens a confirmation
 * dialog, and the dialog's own Logout button is what actually ends the
 * session. Both buttons read "Logout", so the confirm click is scoped to the
 * dialog rather than matched by text across the whole page.
 */
async function logOut() {
  fireEvent.click(screen.getByRole("button", { name: "Logout" }));

  const dialog = await screen.findByText("Confirm Logout");
  const modal = dialog.closest(".modal-content") as HTMLElement;
  fireEvent.click(within(modal).getByRole("button", { name: "Logout" }));
}

/** Lets a test jump to a route the way a Back button would. */
function BackButton({ to }: { to: string }) {
  const navigate = useNavigate();
  return (
    <button type="button" onClick={() => navigate(to)}>
      simulate browser Back
    </button>
  );
}

function App({ initialRole }: { initialRole: Role | null }) {
  const [role] = useState<Role | null>(initialRole);
  return (
    <>
      <BackButton to="/dashboard" />
      <Routes>
        <Route path="/" element={<LoginScreen />} />
        <Route
          path="/dashboard"
          element={
            <Guard role={role}>
              <ProtectedPage />
            </Guard>
          }
        />
      </Routes>
    </>
  );
}

describe("logout", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("clears the stored session when Logout is pressed", async () => {
    setToken("a-real-looking-jwt");
    setStoredRole("admin");

    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <App initialRole="admin" />
      </MemoryRouter>
    );

    expect(screen.getByText("Confidential Applicant Data")).toBeInTheDocument();

    await logOut();

    await waitFor(() => {
      expect(screen.getByText("Sign in to ADMIT")).toBeInTheDocument();
    });

    // The session is genuinely gone, not merely navigated away from.
    expect(getToken()).toBeNull();
    expect(getStoredRole()).toBeNull();
  });

  it("does not let the Back button return to a protected page after logout", async () => {
    setToken("a-real-looking-jwt");
    setStoredRole("admin");

    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        {/* Stale in-memory role on purpose: this is exactly the state the old
            guard trusted, and the bug depended on. */}
        <App initialRole="admin" />
      </MemoryRouter>
    );

    await logOut();
    await waitFor(() => {
      expect(screen.getByText("Sign in to ADMIT")).toBeInTheDocument();
    });

    // Now go back to the protected URL, as the browser Back button would.
    fireEvent.click(screen.getByText("simulate browser Back"));

    await waitFor(() => {
      expect(screen.getByText("Sign in to ADMIT")).toBeInTheDocument();
    });
    expect(screen.queryByText("Confidential Applicant Data")).not.toBeInTheDocument();
  });

  it("keeps a signed-in user signed in across a refresh", () => {
    setToken("a-real-looking-jwt");
    setStoredRole("convener");

    // A refresh remounts with no in-memory role — the token and stored role
    // are all that remain, and they must be enough.
    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <App initialRole={null} />
      </MemoryRouter>
    );

    expect(screen.getByText("Confidential Applicant Data")).toBeInTheDocument();
  });

  it("redirects to login when there is no token at all", () => {
    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <App initialRole={null} />
      </MemoryRouter>
    );

    expect(screen.getByText("Sign in to ADMIT")).toBeInTheDocument();
    expect(screen.queryByText("Confidential Applicant Data")).not.toBeInTheDocument();
  });
});
