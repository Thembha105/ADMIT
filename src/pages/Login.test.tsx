import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { describe, it, expect, vi, beforeEach } from "vitest";

import Login from "../pages/Login";
import { login, ApiError } from "../api/client";

// Mocks only `login` — ApiError stays real, since several tests construct
// a real ApiError to simulate what the backend would throw.
vi.mock("../api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/client")>()),
  login: vi.fn(),
}));

const mockNavigate = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>(
    "react-router-dom"
  );
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  };
});

function renderLogin(onLogin = vi.fn()) {
  render(
    <MemoryRouter>
      <Login onLogin={onLogin} />
    </MemoryRouter>
  );
  return onLogin;
}

describe("Login page", () => {
  beforeEach(() => {
    vi.mocked(login).mockReset();
    mockNavigate.mockReset();
  });

  it("renders the login page correctly", () => {
    renderLogin();

    expect(screen.getByRole("heading", { name: "Admit" })).toBeInTheDocument();
    expect(screen.getByLabelText("Username")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("does not call the backend when username and password are empty", async () => {
    const onLogin = renderLogin();

    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(
      await screen.findByText("Please enter both a username and a password.")
    ).toBeInTheDocument();
    expect(login).not.toHaveBeenCalled();
    expect(onLogin).not.toHaveBeenCalled();
  });

  // Login.tsx no longer branches on hardcoded credential strings — it
  // calls the real login() for every role and trusts whatever role comes
  // back, so one parametrized test covers all of them.
  const roles = ["admin", "convener", "committee_member"] as const;

  roles.forEach((role) => {
    it(`logs in successfully as a ${role} and navigates to the dashboard`, async () => {
      vi.mocked(login).mockResolvedValueOnce({
        access_token: "fake-token",
        token_type: "bearer",
        user_id: 1,
        role,
      });
      const onLogin = renderLogin();

      fireEvent.change(screen.getByLabelText("Username"), {
        target: { value: "someuser" },
      });
      fireEvent.change(screen.getByLabelText("Password"), {
        target: { value: "test-password" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

      await waitFor(() => expect(login).toHaveBeenCalledTimes(1));
      expect(login).toHaveBeenCalledWith({
        username: "someuser",
        password: "test-password",
      });
      expect(onLogin).toHaveBeenCalledWith(role);
      expect(mockNavigate).toHaveBeenCalledWith("/dashboard", { replace: true });
    });
  });

  it("shows an error when the backend returns 401, without navigating", async () => {
    vi.mocked(login).mockRejectedValueOnce(
      new ApiError(401, "Invalid username or password")
    );
    const onLogin = renderLogin();

    fireEvent.change(screen.getByLabelText("Username"), {
      target: { value: "admin" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "wrong-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(
      await screen.findByText("Incorrect username or password.")
    ).toBeInTheDocument();
    expect(onLogin).not.toHaveBeenCalled();
    expect(mockNavigate).not.toHaveBeenCalled();
  });

  it("shows an inactive-account message when the backend returns 403", async () => {
    vi.mocked(login).mockRejectedValueOnce(
      new ApiError(403, "Inactive")
    );
    renderLogin();

    fireEvent.change(screen.getByLabelText("Username"), {
      target: { value: "admin" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "test-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(
      await screen.findByText("This account is inactive. Contact an administrator.")
    ).toBeInTheDocument();
  });

  it("shows the status and message for any other backend error", async () => {
    vi.mocked(login).mockRejectedValueOnce(
      new ApiError(500, "Internal server error")
    );
    renderLogin();

    fireEvent.change(screen.getByLabelText("Username"), {
      target: { value: "admin" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "test-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(
      await screen.findByText("Login failed (500). Internal server error")
    ).toBeInTheDocument();
  });

  it("shows a server-unreachable message when the request never reaches the backend", async () => {
    vi.mocked(login).mockRejectedValueOnce(new Error("Failed to fetch"));
    renderLogin();

    fireEvent.change(screen.getByLabelText("Username"), {
      target: { value: "admin" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "some-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(
      await screen.findByText("Could not reach the server. Is the backend running?")
    ).toBeInTheDocument();
  });

  it("submits the login when Enter is pressed in the password field", async () => {
    vi.mocked(login).mockResolvedValueOnce({
      access_token: "t",
      token_type: "bearer",
      user_id: 1,
      role: "admin",
    });
    renderLogin();

    fireEvent.change(screen.getByLabelText("Username"), {
      target: { value: "admin" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "test-password" },
    });
    fireEvent.keyDown(screen.getByLabelText("Password"), { key: "Enter", code: "Enter" });

    await waitFor(() => expect(login).toHaveBeenCalledTimes(1));
  });

  it("shows a loading state while login is in progress, then disables both inputs", async () => {
    let resolveLogin!: (value: { access_token: string; token_type: string; user_id: number; role: string }) => void;
    vi.mocked(login).mockImplementation(
      () => new Promise((resolve) => { resolveLogin = resolve; })
    );
    renderLogin();

    const usernameInput = screen.getByLabelText("Username");
    const passwordInput = screen.getByLabelText("Password");
    fireEvent.change(usernameInput, { target: { value: "admin" } });
    fireEvent.change(passwordInput, { target: { value: "test-password" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("button", { name: "Signing in..." })).toBeInTheDocument();
    expect(usernameInput).toBeDisabled();
    expect(passwordInput).toBeDisabled();

    resolveLogin({ access_token: "t", token_type: "bearer", user_id: 1, role: "admin" });
  });

  it("trims surrounding whitespace from the username before calling the backend", async () => {
    vi.mocked(login).mockResolvedValueOnce({
      access_token: "t",
      token_type: "bearer",
      user_id: 1,
      role: "admin",
    });
    renderLogin();

    fireEvent.change(screen.getByLabelText("Username"), {
      target: { value: "  admin  " },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "test-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() =>
      expect(login).toHaveBeenCalledWith({ username: "admin", password: "test-password" })
    );
  });
});
