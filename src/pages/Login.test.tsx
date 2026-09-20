import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, it, expect, vi, beforeEach } from "vitest";

import Login from "./Login";
import { login, ApiError } from "../api/client";


// Mock the API client.
// This allows us to test how Login.tsx behaves when the backend
// returns different results.
vi.mock("../api/client", () => {
  class ApiError extends Error {
    status: number;

    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  }

  return {
    login: vi.fn(),
    ApiError,
  };
});


// Mock React Router's navigate function.
// This allows us to check that successful login navigates
// to the dashboard.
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


describe("Login page", () => {

  beforeEach(() => {
    vi.clearAllMocks();
  });


  // ---------------------------------------------------------
  // TEST 1: PAGE RENDERS
  // ---------------------------------------------------------

  it("renders the login page correctly", () => {
    render(
      <MemoryRouter>
        <Login onLogin={vi.fn()} />
      </MemoryRouter>
    );

    expect(
      screen.getByRole("heading", { name: "Admit" })
    ).toBeInTheDocument();

    expect(
      screen.getByLabelText("Username")
    ).toBeInTheDocument();

    expect(
      screen.getByLabelText("Password")
    ).toBeInTheDocument();

    expect(
      screen.getByRole("button", { name: "Sign in" })
    ).toBeInTheDocument();
  });


  // ---------------------------------------------------------
  // TEST 2: EMPTY FORM
  // ---------------------------------------------------------

  it("does not call the backend when username and password are empty", async () => {
    const mockOnLogin = vi.fn();

    render(
      <MemoryRouter>
        <Login onLogin={mockOnLogin} />
      </MemoryRouter>
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Sign in" })
    );

    expect(
      await screen.findByText(
        "Please enter both a username and a password."
      )
    ).toBeInTheDocument();

    expect(login).not.toHaveBeenCalled();
    expect(mockOnLogin).not.toHaveBeenCalled();
  });


  // ---------------------------------------------------------
  // TESTS 3–7: FIVE DIFFERENT USER ROLES
  // ---------------------------------------------------------

  const testAccounts = [
    {
      username: "admin",
      role: "admin",
    },
    {
      username: "test_convener",
      role: "convener",
    },
    {
      username: "test_committee",
      role: "committee_member",
    },
    {
      username: "test_committee2",
      role: "committee_member",
    },
    {
      username: "test_committee3",
      role: "committee_member",
    },
  ] as const;


  testAccounts.forEach(({ username, role }) => {

    it(`logs in successfully as ${username}`, async () => {
      const mockOnLogin = vi.fn();

      vi.mocked(login).mockResolvedValue({
        role,
      });

      render(
        <MemoryRouter>
          <Login onLogin={mockOnLogin} />
        </MemoryRouter>
      );

      fireEvent.change(
        screen.getByLabelText("Username"),
        {
          target: { value: username },
        }
      );

      fireEvent.change(
        screen.getByLabelText("Password"),
        {
          target: { value: "test-password" },
        }
      );

      fireEvent.click(
        screen.getByRole("button", { name: "Sign in" })
      );

      await waitFor(() => {
        expect(login).toHaveBeenCalledTimes(1);
      });

      expect(login).toHaveBeenCalledWith({
        username,
        password: "test-password",
      });

      expect(mockOnLogin).toHaveBeenCalledWith(role);

      expect(mockNavigate).toHaveBeenCalledWith(
        "/dashboard",
        { replace: true }
      );
    });

  });


  // ---------------------------------------------------------
  // TEST 8: WRONG PASSWORD / USERNAME
  // ---------------------------------------------------------

  it("shows an error when the backend returns 401", async () => {
    const mockOnLogin = vi.fn();

    vi.mocked(login).mockRejectedValue(
      new ApiError(401, "Invalid username or password")
    );

    render(
      <MemoryRouter>
        <Login onLogin={mockOnLogin} />
      </MemoryRouter>
    );

    fireEvent.change(
      screen.getByLabelText("Username"),
      {
        target: { value: "admin" },
      }
    );

    fireEvent.change(
      screen.getByLabelText("Password"),
      {
        target: { value: "wrong-password" },
      }
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Sign in" })
    );

    expect(
      await screen.findByText(
        "Incorrect username or password."
      )
    ).toBeInTheDocument();

    expect(mockOnLogin).not.toHaveBeenCalled();
    expect(mockNavigate).not.toHaveBeenCalled();
  });


  

  // ---------------------------------------------------------
  // TEST 10: BACKEND CANNOT BE REACHED
  // ---------------------------------------------------------

  it("shows a server error when the backend cannot be reached", async () => {
    vi.mocked(login).mockRejectedValue(
      new Error("Failed to fetch")
    );

    render(
      <MemoryRouter>
        <Login onLogin={vi.fn()} />
      </MemoryRouter>
    );

    fireEvent.change(
      screen.getByLabelText("Username"),
      {
        target: { value: "admin" },
      }
    );

    fireEvent.change(
      screen.getByLabelText("Password"),
      {
        target: { value: "some-password" },
      }
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Sign in" })
    );

    expect(
      await screen.findByText(
        "Could not reach the server. Is the backend running?"
      )
    ).toBeInTheDocument();

    expect(mockNavigate).not.toHaveBeenCalled();
  });


  // ---------------------------------------------------------
  // TEST 11: ENTER KEY SUBMITS
  // ---------------------------------------------------------

  it("submits the login when Enter is pressed", async () => {
    vi.mocked(login).mockResolvedValue({
      role: "admin",
    });

    render(
      <MemoryRouter>
        <Login onLogin={vi.fn()} />
      </MemoryRouter>
    );

    fireEvent.change(
      screen.getByLabelText("Username"),
      {
        target: { value: "admin" },
      }
    );

    fireEvent.change(
      screen.getByLabelText("Password"),
      {
        target: { value: "test-password" },
      }
    );

    fireEvent.keyDown(
      screen.getByLabelText("Password"),
      {
        key: "Enter",
        code: "Enter",
      }
    );

    await waitFor(() => {
      expect(login).toHaveBeenCalledTimes(1);
    });
  });


  // ---------------------------------------------------------
  // TEST 12: LOADING STATE
  // ---------------------------------------------------------

  it("shows the loading state while login is being processed", async () => {
    let resolveLogin!: (value: { role: "admin" }) => void;

    vi.mocked(login).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveLogin = resolve;
        })
    );

    render(
      <MemoryRouter>
        <Login onLogin={vi.fn()} />
      </MemoryRouter>
    );

    const usernameInput = screen.getByLabelText("Username");
    const passwordInput = screen.getByLabelText("Password");

    fireEvent.change(usernameInput, {
      target: { value: "admin" },
    });

    fireEvent.change(passwordInput, {
      target: { value: "test-password" },
    });

    fireEvent.click(
      screen.getByRole("button", { name: "Sign in" })
    );

    expect(
      await screen.findByRole("button", { name: "Signing in..." })
    ).toBeInTheDocument();

    expect(usernameInput).toBeDisabled();
    expect(passwordInput).toBeDisabled();

    resolveLogin({ role: "admin" });
  });


  // ---------------------------------------------------------
  // TEST 13: USERNAME IS TRIMMED
  // ---------------------------------------------------------

  it("removes whitespace around the username before calling the backend", async () => {
    vi.mocked(login).mockResolvedValue({
      role: "admin",
    });

    render(
      <MemoryRouter>
        <Login onLogin={vi.fn()} />
      </MemoryRouter>
    );

    fireEvent.change(
      screen.getByLabelText("Username"),
      {
        target: { value: "  admin  " },
      }
    );

    fireEvent.change(
      screen.getByLabelText("Password"),
      {
        target: { value: "test-password" },
      }
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Sign in" })
    );

    await waitFor(() => {
      expect(login).toHaveBeenCalledWith({
        username: "admin",
        password: "test-password",
      });
    });
  });

});