import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";
import { describe, it, expect, vi, beforeEach } from "vitest";

import Login from "./Login";

// CHANGED: Login.tsx now calls the real login() from ../api/client instead
// of checking hardcoded mock credentials inline. Since these are unit tests
// (no real backend running), login() is mocked here — each test controls
// what it resolves/rejects with, instead of hitting an actual server.
import { login } from "../api/client";

vi.mock("../api/client", () => ({
  login: vi.fn(),
}));

function LocationDisplay() {
  const location = useLocation();
  return <div data-testid="location">{location.pathname}</div>;
}

// ADDED: shared render helper — every test needs the same Router/Routes
// wrapper, so this avoids repeating it in each test.
function renderLogin(onLogin = vi.fn()) {
  render(
    <MemoryRouter initialEntries={["/"]}>
      <Routes>
        <Route path="/" element={<Login onLogin={onLogin} />} />
        <Route path="/dashboard" element={<LocationDisplay />} />
      </Routes>
    </MemoryRouter>
  );
  return onLogin;
}

describe("Login", () => {
  beforeEach(() => {
    // ADDED: reset the mock's call history/behavior between tests, so one
    // test's mockResolvedValueOnce/mockRejectedValueOnce doesn't leak into
    // the next.
    vi.mocked(login).mockReset();
  });

  // CHANGED: was "allows an administrator to log in", hardcoded email/
  // password check. Now mocks login() to resolve with a real
  // TokenResponse-shaped object, since Login.tsx no longer branches on
  // specific credential strings — it calls the real login() for every role.
  it("logs in an admin and navigates to the dashboard", async () => {
    vi.mocked(login).mockResolvedValueOnce({
      access_token: "fake-token",
      token_type: "bearer",
      user_id: 1,
      role: "admin",
    });

    const onLogin = renderLogin();

    // CHANGED: placeholder is now "Enter your username" — the form field
    // itself changed from email to username (see Login.tsx's comments).
    fireEvent.change(screen.getByPlaceholderText("Enter your username"), {
      target: { value: "admin" },
    });
    fireEvent.change(screen.getByPlaceholderText("Enter your password"), {
      target: { value: "ChangeMe123!" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    // ADDED: login() is now async — the UI update happens after a promise
    // resolves, so waitFor() is required (the old synchronous mock-credential
    // check didn't need it).
    await waitFor(() => {
      expect(onLogin).toHaveBeenCalledWith("admin");
    });
    await waitFor(() => {
      expect(screen.getByTestId("location")).toHaveTextContent("/dashboard");
    });
  });

  // CHANGED: "convenor" -> "convener", matching the real backend role
  // string now used throughout (see types.ts).
  it("logs in a convener and navigates to the dashboard", async () => {
    vi.mocked(login).mockResolvedValueOnce({
      access_token: "fake-token",
      token_type: "bearer",
      user_id: 2,
      role: "convener",
    });

    const onLogin = renderLogin();

    fireEvent.change(screen.getByPlaceholderText("Enter your username"), {
      target: { value: "test_convener" },
    });
    fireEvent.change(screen.getByPlaceholderText("Enter your password"), {
      target: { value: "TestConvener123!" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(onLogin).toHaveBeenCalledWith("convener");
    });
    await waitFor(() => {
      expect(screen.getByTestId("location")).toHaveTextContent("/dashboard");
    });
  });

  // CHANGED: "committee" -> "committee_member", matching the real backend
  // role string.
  it("logs in a committee member and navigates to the dashboard", async () => {
    vi.mocked(login).mockResolvedValueOnce({
      access_token: "fake-token",
      token_type: "bearer",
      user_id: 3,
      role: "committee_member",
    });

    const onLogin = renderLogin();

    fireEvent.change(screen.getByPlaceholderText("Enter your username"), {
      target: { value: "test_committee" },
    });
    fireEvent.change(screen.getByPlaceholderText("Enter your password"), {
      target: { value: "TestCommittee123!" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(onLogin).toHaveBeenCalledWith("committee_member");
    });
    await waitFor(() => {
      expect(screen.getByTestId("location")).toHaveTextContent("/dashboard");
    });
  });

  // CHANGED: was "rejects incorrect credentials", spied on window.alert().
  // Login.tsx no longer uses alert() at all — errors show via inline
  // `error` state instead. This test now checks for that text on the page,
  // and simulates a backend rejection by making the mocked login() reject
  // — the same way the real ApiError would on a 401.
  it("shows an inline error on incorrect credentials, without navigating", async () => {
    vi.mocked(login).mockRejectedValueOnce(new Error("Invalid credentials"));

    const onLogin = renderLogin();

    fireEvent.change(screen.getByPlaceholderText("Enter your username"), {
      target: { value: "wronguser" },
    });
    fireEvent.change(screen.getByPlaceholderText("Enter your password"), {
      target: { value: "wrongpassword" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(
        screen.getByText("Incorrect username or password")
      ).toBeInTheDocument();
    });

    expect(onLogin).not.toHaveBeenCalled();
    expect(screen.queryByTestId("location")).not.toBeInTheDocument();
  });
});