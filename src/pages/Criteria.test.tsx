import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import Criteria from "../pages/Criteria";
import { apiFetch } from "../api/client";
import type { Role } from "../types";

vi.mock("../api/client", async () => {
  const actual = await vi.importActual<typeof import("../api/client")>(
    "../api/client"
  );
  return {
    ...actual,
    apiFetch: vi.fn(),
  };
});

const PROGRAM_ID = 1;
const PROGRAMS = [{ id: PROGRAM_ID, name: "MSc Computer Science", code: "CSC" }];

const CSC05_ROW = {
  id: 1,
  program_id: PROGRAM_ID,
  source: "csc05" as const,
  threshold_accept: 75,
  threshold_reject: 60,
  weighting_rules: null,
};

const CSC05_SUMMARY = {
  source: "csc05",
  threshold_accept: 75,
  threshold_reject: 60,
  applicants_total: 20,
  accept_count: 8,
  borderline_count: 5,
  reject_count: 6,
  not_yet_ranked_count: 1,
};

function renderCriteria(role: Role = "convener") {
  render(
    <MemoryRouter>
      <Criteria role={role} />
    </MemoryRouter>
  );
}

// Reads the <label> text of every threshold-item inside a pathway card, in
// DOM order — used to check the summary rows render in the order the
// component's JSX actually lists them, not just that they exist somewhere.
function labelOrder(card: HTMLElement): string[] {
  return Array.from(card.querySelectorAll(".threshold-item label")).map(
    (el) => el.textContent ?? ""
  );
}

describe("Criteria", () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset();
  });

  it("displays existing thresholds and the summary rows in their current order, with no 'not yet rankable' row", async () => {
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockResolvedValueOnce([CSC05_ROW])
      .mockResolvedValueOnce(CSC05_SUMMARY);

    renderCriteria();

    await screen.findByText("75%");
    const card = screen
      .getByText("CSC05 - Internal Students")
      .closest(".program-criteria-card") as HTMLElement;

    expect(labelOrder(card)).toEqual([
      "Accept Threshold:",
      "Reject Threshold:",
      "Borderline (committee review):",
      "Qualify to Accept:",
      "Qualify to Reject:",
    ]);

    // not_yet_ranked_count is still on the mock data, but the component no
    // longer renders anything for it — this fails loudly if that ever
    // changes back, rather than silently passing either way.
    expect(screen.queryByText(/not yet rank/i)).not.toBeInTheDocument();
    expect(screen.queryByText("1 of 20 applicants")).not.toBeInTheDocument();
  });

  it("shows a view-only card (no edit form) for a role that can view but not edit", async () => {
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockResolvedValueOnce([CSC05_ROW])
      .mockResolvedValueOnce(CSC05_SUMMARY);

    renderCriteria("committee_member");

    expect(await screen.findByText("75%")).toBeInTheDocument();
    expect(screen.queryByText("Edit Criteria")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Save CSC05 Criteria/i })
    ).not.toBeInTheDocument();
  });

  it("shows 'no criteria set' for both pathways when neither has one yet", async () => {
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockResolvedValueOnce([]);

    renderCriteria();

    const messages = await screen.findAllByText(
      "No criteria set yet for this pathway."
    );
    expect(messages).toHaveLength(2);
    expect(apiFetch).toHaveBeenCalledTimes(2);
  });

  it("shows a validation error when a threshold field is left empty", async () => {
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockResolvedValueOnce([CSC05_ROW])
      .mockResolvedValueOnce(CSC05_SUMMARY);

    renderCriteria();
    await screen.findByText("75%");

    const acceptInput = screen.getAllByLabelText("Accept Threshold (%):")[0];
    const user = userEvent.setup();
    await user.clear(acceptInput); // leaves it "" — not NaN via Number(), but caught by the explicit empty-string check

    await user.click(
      screen.getByRole("button", { name: /Save CSC05 Criteria/i })
    );

    expect(
      await screen.findByText("Thresholds must be numbers.")
    ).toBeInTheDocument();
    expect(apiFetch).toHaveBeenCalledTimes(3); // no PATCH attempted
  });

  it("shows a validation error when the accept threshold exceeds the maximum", async () => {
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockResolvedValueOnce([CSC05_ROW])
      .mockResolvedValueOnce(CSC05_SUMMARY);

    renderCriteria();
    await screen.findByText("75%");

    const acceptInput = screen.getAllByLabelText("Accept Threshold (%):")[0];
    const user = userEvent.setup();
    await user.clear(acceptInput);
    await user.type(acceptInput, "150");
    await user.click(
      screen.getByRole("button", { name: /Save CSC05 Criteria/i })
    );

    expect(
      await screen.findByText("Accept threshold cannot be more than 100%.")
    ).toBeInTheDocument();
  });

  it("shows a validation error when the reject threshold is below the minimum", async () => {
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockResolvedValueOnce([CSC05_ROW])
      .mockResolvedValueOnce(CSC05_SUMMARY);

    renderCriteria();
    await screen.findByText("75%");

    const rejectInput = screen.getAllByLabelText("Reject Threshold (%):")[0];
    const user = userEvent.setup();
    await user.clear(rejectInput);
    await user.type(rejectInput, "40");
    await user.click(
      screen.getByRole("button", { name: /Save CSC05 Criteria/i })
    );

    expect(
      await screen.findByText("Reject threshold cannot be lower than 50%.")
    ).toBeInTheDocument();
  });

  it("shows a validation error when the accept threshold is not greater than the reject threshold", async () => {
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockResolvedValueOnce([CSC05_ROW])
      .mockResolvedValueOnce(CSC05_SUMMARY);

    renderCriteria();
    await screen.findByText("75%");

    const acceptInput = screen.getAllByLabelText("Accept Threshold (%):")[0];
    const user = userEvent.setup();
    await user.clear(acceptInput);
    await user.type(acceptInput, "55"); // reject stays at 60 -> 55 <= 60

    await user.click(
      screen.getByRole("button", { name: /Save CSC05 Criteria/i })
    );

    expect(
      await screen.findByText(
        "Accept threshold must be greater than reject threshold."
      )
    ).toBeInTheDocument();
  });

  it("shows a 'no changes to save' message and makes no PATCH call when nothing was edited", async () => {
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockResolvedValueOnce([CSC05_ROW])
      .mockResolvedValueOnce(CSC05_SUMMARY);

    renderCriteria();
    await screen.findByText("75%");

    const user = userEvent.setup();
    await user.click(
      screen.getByRole("button", { name: /Save CSC05 Criteria/i })
    );

    expect(
      await screen.findByText("CSC05 - no changes to save.")
    ).toBeInTheDocument();
    expect(apiFetch).toHaveBeenCalledTimes(3); // no PATCH attempted
  });

  it("saves updated thresholds for an existing pathway via PATCH and shows a success message", async () => {
    const updatedRow = { ...CSC05_ROW, threshold_accept: 80 };
    const updatedSummary = { ...CSC05_SUMMARY, threshold_accept: 80, accept_count: 6 };

    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockResolvedValueOnce([CSC05_ROW])
      .mockResolvedValueOnce(CSC05_SUMMARY)
      .mockResolvedValueOnce(updatedRow)
      .mockResolvedValueOnce(updatedSummary);

    renderCriteria();
    await screen.findByText("75%");

    const acceptInput = screen.getAllByLabelText("Accept Threshold (%):")[0];
    const user = userEvent.setup();
    await user.clear(acceptInput);
    await user.type(acceptInput, "80");
    await user.click(
      screen.getByRole("button", { name: /Save CSC05 Criteria/i })
    );

    await waitFor(() => {
      // Only the changed field is sent — threshold_reject (60) is unchanged.
      expect(apiFetch).toHaveBeenCalledWith(`/criteria/${PROGRAM_ID}/csc05`, {
        method: "PATCH",
        body: { threshold_accept: 80 },
      });
    });

    expect(
      await screen.findByText(
        "CSC05 criteria saved. Applications on this pathway have been re-evaluated."
      )
    ).toBeInTheDocument();
    expect(screen.getByText("80%")).toBeInTheDocument();
  });

  it("creates criteria for a pathway that has none yet via POST", async () => {
    const newRow = {
      id: 2,
      program_id: PROGRAM_ID,
      source: "csc06" as const,
      threshold_accept: 70,
      threshold_reject: 55,
      weighting_rules: null,
    };
    const newSummary = {
      source: "csc06",
      threshold_accept: 70,
      threshold_reject: 55,
      applicants_total: 10,
      accept_count: 3,
      borderline_count: 4,
      reject_count: 3,
      not_yet_ranked_count: 0,
    };

    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce(newRow)
      .mockResolvedValueOnce(newSummary);

    renderCriteria();
    await screen.findAllByText("No criteria set yet for this pathway.");

    // Index 1 is the CSC06 card — PATHWAYS renders CSC05 first, CSC06 second.
    const acceptInput = screen.getAllByLabelText("Accept Threshold (%):")[1];
    const rejectInput = screen.getAllByLabelText("Reject Threshold (%):")[1];
    const user = userEvent.setup();
    await user.type(acceptInput, "70");
    await user.type(rejectInput, "55");
    await user.click(
      screen.getByRole("button", { name: /Save CSC06 Criteria/i })
    );

    await waitFor(() => {
      expect(apiFetch).toHaveBeenCalledWith("/criteria/", {
        method: "POST",
        body: {
          program_id: PROGRAM_ID,
          source: "csc06",
          threshold_accept: 70,
          threshold_reject: 55,
          weighting_rules: null,
        },
      });
    });

    expect(
      await screen.findByText(
        "CSC06 criteria saved. Applications on this pathway have been re-evaluated."
      )
    ).toBeInTheDocument();
    expect(screen.getByText("70%")).toBeInTheDocument();
  });

  it("shows a message when no programme exists", async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce([]);

    renderCriteria();

    expect(
      await screen.findByText(
        "No programme found. Create a programme before setting criteria."
      )
    ).toBeInTheDocument();
  });

  it("shows a load error when the initial fetch fails", async () => {
    vi.mocked(apiFetch).mockRejectedValueOnce(new Error("network down"));

    renderCriteria();

    expect(
      await screen.findByText(
        "Could not load criteria. Is the backend running?"
      )
    ).toBeInTheDocument();
  });

  // See the file-level note above: not reachable through any value Role can
  // currently hold. This documents the CURRENT (empty-page) behavior for a
  // role canViewCriteria rejects, not a state a real user can produce today.
  it("renders only the page header — no criteria cards, no explanatory message — for a role that cannot view", async () => {
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(PROGRAMS)
      .mockResolvedValueOnce([CSC05_ROW])
      .mockResolvedValueOnce(CSC05_SUMMARY);

    render(
      <MemoryRouter>
        <Criteria role={"unknown-role" as unknown as Role} />
      </MemoryRouter>
    );

    expect(screen.getByText("Admissions Criteria")).toBeInTheDocument();
    expect(
      screen.queryByText(
        "You don't have permission to view admissions criteria."
      )
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("CSC05 - Internal Students")
    ).not.toBeInTheDocument();

    // Stays that way: nothing is loaded, so no cards or messages appear later
    await waitFor(() => {
      expect(apiFetch).not.toHaveBeenCalled();
    });
    expect(screen.queryByText("Loading criteria...")).not.toBeInTheDocument();
    expect(screen.queryByText(/CSC05/)).not.toBeInTheDocument();
    expect(screen.queryByText(/CSC06/)).not.toBeInTheDocument();
  });
});
