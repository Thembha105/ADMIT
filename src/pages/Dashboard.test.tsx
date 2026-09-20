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

// Shaped like GET /stats/program/{id} (stats_service.get_program_stats).
// Every count is different, so each card can be checked by its own number.
const STATS = {
  total: 142,
  internal: 98,
  external: 44,
  applied: 100,
  reviewed: 12,
  ready_to_register: 9,
  under_review: 21,
  conditional_offers: 15,
  firm_offers: 30,
  rejected: 5,
  no_decision_yet: 71,
};

// The number shown on the card with this label
function cardValue(label: string): string {
  const card = screen.getByText(label).closest(".dashboard-card");
  return card?.querySelector(".dashboard-value")?.textContent ?? "";
}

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
      .mockResolvedValueOnce(STATS);

    render(
      <MemoryRouter>
        <Dashboard role="admin" />
      </MemoryRouter>
    );

    // Programme name is displayed
    expect(
      await screen.findByText(
        "Overview of current admissions - Computer Science Honours (CSC)"
      )
    ).toBeInTheDocument();

    // Each card shows its own statistic
    expect(cardValue("Total Applicants")).toBe("142");
    expect(cardValue("Internal (CSC05)")).toBe("98");
    expect(cardValue("External (CSC06)")).toBe("44");
    expect(cardValue("Reviewed (Committee only)")).toBe("12");
    expect(cardValue("Under Committee Review")).toBe("21");
    expect(cardValue("Conditional Offers")).toBe("15");
    expect(cardValue("Firm Offers")).toBe("30");
    expect(cardValue("Rejected")).toBe("5");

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
    // No numbers are made up: the cards stay on "-"
    expect(cardValue("Total Applicants")).toBe("-");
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
      .mockResolvedValueOnce(STATS);

    render(
      <MemoryRouter>
        <Dashboard role="admin" />
      </MemoryRouter>
    );

    expect(screen.getByRole("heading", { name: "Dashboard" })).toBeInTheDocument();

    await screen.findByText("142");
  });
});