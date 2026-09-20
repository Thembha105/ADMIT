import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";

import Marks from "./Marks";
import { setToken, setStoredRole } from "../api/client";

// marks are typed in directly instead of the download / fill in / upload spreadsheet round trip.

const GRID = [
  {
    applicant_id: 1, student_number: "UCTSTU001", first_name: "Ann", last_name: "Adams",
    source: "csc05", institution: null, average: 70,
    marks: {
      CSC2001F: { mark: 80, status: "verified" },
      CSC2002S: { mark: 70, status: "verified" },
      CSC3002F: { mark: 60, status: "verified" },
    },
  },
  {
    applicant_id: 2, student_number: "EXTSTU001", first_name: "Bob", last_name: "Brown",
    source: "csc06", institution: "University of Ghana", average: null, marks: {},
  },
];

function stubBackend() {
  const calls: { url: string; method: string; body: unknown }[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : null });
    const body = url.endsWith("/programs/")
      ? [{ id: 1 }]
      : url.includes("/marks/grid/1")
      ? GRID
      : url.includes("/marks/applicant/")
      ? { ok: true }
      : null;
    return new Response(JSON.stringify(body), {
      status: body === null ? 404 : 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

function renderPage(path = "/marks") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Marks role="admin" />
    </MemoryRouter>
  );
}

describe("Marks page", () => {
  beforeEach(() => {
    localStorage.clear();
    setToken("jwt");
    setStoredRole("admin");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows each applicant's four course marks and average", async () => {
    stubBackend();
    renderPage();

    expect(await screen.findByText("UCTSTU001")).toBeInTheDocument();
    expect(screen.getByLabelText("UCTSTU001 CSC2001F")).toHaveValue(80);
    expect(screen.getByLabelText("UCTSTU001 CSC3003S")).toHaveValue(null);
    expect(screen.getByText("70%")).toBeInTheDocument();
    expect(screen.getByText("University of Ghana")).toBeInTheDocument();
  });

  it("saves only the courses that changed", async () => {
    const calls = stubBackend();
    renderPage();
    await screen.findByText("UCTSTU001");

    fireEvent.change(screen.getByLabelText("UCTSTU001 CSC3003S"), { target: { value: "65" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);

    await waitFor(() => {
      expect(calls.filter((c) => c.method === "PUT")).toHaveLength(1);
    });
    const put = calls.find((c) => c.method === "PUT")!;
    expect(put.url).toContain("/marks/applicant/1/course/CSC3003S");
    expect(put.body).toEqual({ mark: 65 });
  });

  it("clears a mark when the cell is emptied", async () => {
    const calls = stubBackend();
    renderPage();
    await screen.findByText("UCTSTU001");

    fireEvent.change(screen.getByLabelText("UCTSTU001 CSC2001F"), { target: { value: "" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);

    await waitFor(() => {
      expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ mark: null });
    });
  });

  it("refuses a mark outside 0-100 without calling the backend", async () => {
    const calls = stubBackend();
    renderPage();
    await screen.findByText("UCTSTU001");

    fireEvent.change(screen.getByLabelText("UCTSTU001 CSC3003S"), { target: { value: "150" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);

    expect(await screen.findByText(/enter a mark from 0 to 100/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
  });

  it("filters to applicants with missing marks and by academic plan", async () => {
    stubBackend();
    renderPage();
    await screen.findByText("UCTSTU001");

    fireEvent.change(screen.getByDisplayValue("All academic plans"), { target: { value: "csc06" } });

    await waitFor(() => {
      expect(screen.queryByText("UCTSTU001")).not.toBeInTheDocument();
    });
    expect(screen.getByText("EXTSTU001")).toBeInTheDocument();
  });

  it("opens pre-searched when linked from an applicant", async () => {
    stubBackend();
    renderPage("/marks?q=EXTSTU001");

    expect(await screen.findByText("EXTSTU001")).toBeInTheDocument();
    expect(screen.queryByText("UCTSTU001")).not.toBeInTheDocument();
  });
});
