import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";
import { describe, it, expect, vi, beforeEach } from "vitest";

import Login from "./Login";
import { login, ApiError } from "../api/client";

vi.mock("../api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/client")>()),
  login: vi.fn(),
}));

function LocationDisplay() {
  const location = useLocation();
  return <div data-testid="location">{location.pathname}</div>;
}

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
    // reset the mock's call history/behavior between tests, so one
    // test's mockResolvedValueOnce/mockRejectedValueOnce doesn't leak into
    // the next.
    vi.mocked(login).mockReset();
  });

  // mocks login() to resolve with a real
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

    // placeholder is "Enter your username" — the form field
    // itself changed from email to username (see Login.tsx's comments).
    fireEvent.change(screen.getByPlaceholderText("Enter your username"), {
      target: { value: "admin" },
    });
    fireEvent.change(screen.getByPlaceholderText("Enter your password"), {
      target: { value: "ChangeMe123!" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    // login() is async - the UI update happens after a promise
    // resolves, so waitFor() is required (the old synchronous mock-credential
    // check didn't need it).
    await waitFor(() => {
      expect(onLogin).toHaveBeenCalledWith("admin");
    });
    await waitFor(() => {
      expect(screen.getByTestId("location")).toHaveTextContent("/dashboard");
    });
  });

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

//This test now checks for that text on the page,
  // and simulates a backend rejection by making the mocked login() reject
  //  the same way the real ApiError would on a 401.
  it("shows an inline error on incorrect credentials, without navigating", async () => {
    vi.mocked(login).mockRejectedValueOnce(new ApiError(401, "Invalid credentials"));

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
        screen.getByText("Incorrect username or password.")
      ).toBeInTheDocument();
    });

    expect(onLogin).not.toHaveBeenCalled();
    expect(screen.queryByTestId("location")).not.toBeInTheDocument();
  });

  // Types a username and password into the form, so each new test below
  // only has to say what is different about it.
  function fillIn(username = "admin", password = "ChangeMe123!") {
    fireEvent.change(screen.getByPlaceholderText("Enter your username"), {
      target: { value: username },
    });
    fireEvent.change(screen.getByPlaceholderText("Enter your password"), {
      target: { value: password },
    });
  }

  it("navigates to /dashboard after a successful login", async () => {
    vi.mocked(login).mockResolvedValueOnce({
      access_token: "fake-token",
      token_type: "bearer",
      user_id: 1,
      role: "admin",
    });

    renderLogin();
    fillIn();
    // Before signing in, the dashboard route is not showing
    expect(screen.queryByTestId("location")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByTestId("location")).toHaveTextContent("/dashboard");
    // The login form is gone once the user has moved on
    expect(screen.queryByPlaceholderText("Enter your username")).not.toBeInTheDocument();
  });

  it("shows the server's error when the login request fails", async () => {
    vi.mocked(login).mockRejectedValueOnce(new ApiError(500, "Internal server error"));

    const onLogin = renderLogin();
    fillIn();
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(
      await screen.findByText("Login failed (500). Internal server error")
    ).toBeInTheDocument();
    expect(onLogin).not.toHaveBeenCalled();
  });

  it("disables the form while the login request is in progress, so it can't be sent twice", async () => {
    // A login() that stays pending until the test lets it finish
    let finish!: (value: Awaited<ReturnType<typeof login>>) => void;
    vi.mocked(login).mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      })
    );

    renderLogin();
    fillIn();
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    const button = await screen.findByRole("button", { name: "Signing in..." });
    expect(button).toBeDisabled();
    expect(screen.getByPlaceholderText("Enter your username")).toBeDisabled();
    expect(screen.getByPlaceholderText("Enter your password")).toBeDisabled();

    // A second click while waiting does not send a second request
    fireEvent.click(button);
    expect(login).toHaveBeenCalledTimes(1);

    finish({ access_token: "fake-token", token_type: "bearer", user_id: 1, role: "admin" });
    expect(await screen.findByTestId("location")).toHaveTextContent("/dashboard");
  });

  it("submits the login when Enter is pressed in an input", async () => {
    vi.mocked(login).mockResolvedValueOnce({
      access_token: "fake-token",
      token_type: "bearer",
      user_id: 1,
      role: "admin",
    });

    renderLogin();
    fillIn();
    fireEvent.keyDown(screen.getByPlaceholderText("Enter your password"), { key: "Enter" });

    await waitFor(() => {
      expect(login).toHaveBeenCalledWith({ username: "admin", password: "ChangeMe123!" });
    });
  });

  it("trims spaces from the start and end of the username before sending it", async () => {
    vi.mocked(login).mockResolvedValueOnce({
      access_token: "fake-token",
      token_type: "bearer",
      user_id: 1,
      role: "admin",
    });

    renderLogin();
    fillIn("   admin  ", "ChangeMe123!");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(login).toHaveBeenCalledWith({ username: "admin", password: "ChangeMe123!" });
    });
  });

  it("shows a clear message for other unsuccessful logins (inactive account, server unreachable)", async () => {
    // The backend answers 403 for a deactivated account
    vi.mocked(login).mockRejectedValueOnce(new ApiError(403, "Inactive user"));
    const onLogin = renderLogin();
    fillIn();
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(
      await screen.findByText("This account is inactive. Contact an administrator.")
    ).toBeInTheDocument();

    // No ApiError at all means the request never reached the backend
    vi.mocked(login).mockRejectedValueOnce(new TypeError("Failed to fetch"));
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(
      await screen.findByText("Could not reach the server. Is the backend running?")
    ).toBeInTheDocument();

    expect(onLogin).not.toHaveBeenCalled();
    expect(screen.queryByTestId("location")).not.toBeInTheDocument();
  });
});
