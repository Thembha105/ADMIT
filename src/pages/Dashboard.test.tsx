import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, it, expect, vi, beforeEach } from "vitest";

import Dashboard from "./Dashboard";
import { apiFetch } from "../api/client";

// Mock the API client
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(),
  ApiError: class ApiError extends Error {},
}));

const mockedApiFetch = vi.mocked(apiFetch);

describe("Dashboard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("loads the programme and displays dashboard statistics", async () => {
    mockedApiFetch
      .mockResolvedValueOnce([
        {
          id: 1,
          name: "Computer Science Honours",
          code: "CSC",
        },
      ])
      .mockResolvedValueOnce({
        total: 142,
        internal: 98,
        external: 44,
        applied: 100,
        reviewed: 76,
        decision_pending: 20,
        under_review: 10,
        conditional_offers: 15,
        firm_offers: 30,
        rejected: 5,
        no_decision_yet: 20,
      });

    render(
      <MemoryRouter>
        <Dashboard role="admin" />
      </MemoryRouter>
    );

    // Programme name is displayed
    expect(
      await screen.findByText(
        "Overview of current admissions — Computer Science Honours (CSC)"
      )
    ).toBeInTheDocument();

    // Important dashboard statistics are displayed
    expect(screen.getByText("142")).toBeInTheDocument();
    expect(screen.getByText("98")).toBeInTheDocument();
    expect(screen.getByText("44")).toBeInTheDocument();
    expect(screen.getByText("76")).toBeInTheDocument();
    expect(screen.getByText("15")).toBeInTheDocument();
    expect(screen.getByText("30")).toBeInTheDocument();

    // Check that the correct API endpoints were called
    expect(mockedApiFetch).toHaveBeenNthCalledWith(1, "/programs/");
    expect(mockedApiFetch).toHaveBeenNthCalledWith(
      2,
      "/stats/program/1"
    );
  });

  it("shows an error when the dashboard API fails", async () => {
    mockedApiFetch.mockRejectedValueOnce(
      new Error("Backend connection failed")
    );

    render(
      <MemoryRouter>
        <Dashboard role="admin" />
      </MemoryRouter>
    );

    expect(
      await screen.findByText(
        "Could not load statistics. Is the backend running?"
      )
    ).toBeInTheDocument();
  });

  it("shows an error when no programme exists", async () => {
    mockedApiFetch.mockResolvedValueOnce([]);

    render(
      <MemoryRouter>
        <Dashboard role="admin" />
      </MemoryRouter>
    );

    expect(
      await screen.findByText(
        "No programme found. Create a programme to see statistics."
      )
    ).toBeInTheDocument();

    // Statistics endpoint should not be called
    expect(mockedApiFetch).toHaveBeenCalledTimes(1);
    expect(mockedApiFetch).toHaveBeenCalledWith("/programs/");
  });

  it("displays the dashboard heading", async () => {
    mockedApiFetch
      .mockResolvedValueOnce([
        {
          id: 1,
          name: "Computer Science Honours",
          code: "CSC",
        },
      ])
      .mockResolvedValueOnce({
        total: 142,
        internal: 98,
        external: 44,
        applied: 100,
        reviewed: 76,
        decision_pending: 20,
        under_review: 10,
        conditional_offers: 15,
        firm_offers: 30,
        rejected: 5,
        no_decision_yet: 20,
      });

    render(
      <MemoryRouter>
        <Dashboard role="admin" />
      </MemoryRouter>
    );

    expect(screen.getByRole("heading", { name: "Dashboard" })).toBeInTheDocument();

    await screen.findByText("142");
  });
});