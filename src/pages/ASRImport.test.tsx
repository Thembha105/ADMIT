import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import ASRImport from "../pages/ASRImport";
import { apiFetch, apiUpload, ApiError } from "../api/client";
import type { Role } from "../types";

vi.mock("../api/client", async () => {
  const actual = await vi.importActual<typeof import("../api/client")>(
    "../api/client"
  );
  return {
    ...actual,
    apiFetch: vi.fn(),
    apiUpload: vi.fn(),
  };
});

const PROGRAMS = [
  {
    id: 1,
    name: "MSc Computer Science",
    code: "CSC",
    convener_id: null,
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
  },
];

const IMPORT_RESULT = {
  id: 1,
  program_id: 1,
  applicants_created: 5,
  applicants_updated: 0,
  applications_created: 5,
  marks_created: 20,
  marks_updated: 0,
  rows_skipped: 0,
  flagged_count: 0,
  imported_at: "2026-01-01T00:00:00Z",
};

function renderASRImport(role: Role = "admin") {
  return render(
    <MemoryRouter>
      <ASRImport role={role} />
    </MemoryRouter>
  );
}

function makeFile(name: string, type: string) {
  return new File(["dummy file content"], name, { type });
}

async function waitForProgramReady() {
  await screen.findByText(/Importing into:/);
}

// userEvent.upload() simulates a real OS file picker, which respects the
// input's `accept` attribute — a file that doesn't match ".xlsx,.xls,.csv"
// is silently dropped before it ever reaches the component, so
// handleFileChange's own validation never runs. That's exactly the browser
// behavior the component's own isValidSpreadsheet() check exists to defend
// against ("a soft browser hint only", per this file's comments) — a user
// can bypass `accept` by choosing "All Files" in their OS dialog. To test
// THAT path, this fires a raw change event with the files set directly,
// bypassing userEvent's accept-aware filtering the same way.
function selectFilesBypassingAccept(input: HTMLInputElement, files: File[]) {
  Object.defineProperty(input, "files", {
    value: files,
    configurable: true,
  });
  fireEvent.change(input);
}

// Looks up a result value by its label, rather than by the number itself —
// several ImportResult fields can legitimately share the same value (e.g.
// two counts both being 0), which makes getByText(String(n)) ambiguous.
function resultValueFor(labelText: string): string {
  const label = screen.getByText(labelText);
  return label.nextElementSibling?.textContent ?? "";
}

describe("ASRImport", () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset();
    vi.mocked(apiUpload).mockReset();
    vi.mocked(apiFetch).mockResolvedValue(PROGRAMS);
  });

  it("accepts a valid .xlsx file and uploads it successfully", async () => {
    vi.mocked(apiUpload).mockResolvedValueOnce(IMPORT_RESULT);

    const { container } = renderASRImport();
    await waitForProgramReady();

    const file = makeFile("asr-export.xlsx", "application/vnd.ms-excel");
    const input = container.querySelector(
      "input[type='file']"
    ) as HTMLInputElement;
    const user = userEvent.setup();
    await user.upload(input, file);

    expect(screen.getByText("asr-export.xlsx")).toBeInTheDocument();
    expect(
      screen.queryByText(/only \.xlsx, \.xls or \.csv files are accepted/)
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /upload/i }));

    await waitFor(() => {
      expect(apiUpload).toHaveBeenCalledWith(
        "/imports/batch/1",
        [file],
        "files"
      );
    });

    expect(await screen.findByText("Import Complete")).toBeInTheDocument();
    expect(resultValueFor("Applicants Created")).toBe("5");
  });

  // New in this version — .csv is now an accepted extension alongside
  // .xlsx/.xls, so this is worth its own dedicated test rather than
  // assuming it behaves like the .xlsx case.
  it("accepts a valid .csv file and uploads it successfully", async () => {
    vi.mocked(apiUpload).mockResolvedValueOnce(IMPORT_RESULT);

    const { container } = renderASRImport();
    await waitForProgramReady();

    const file = makeFile("asr-export.csv", "text/csv");
    const input = container.querySelector(
      "input[type='file']"
    ) as HTMLInputElement;
    const user = userEvent.setup();
    await user.upload(input, file);

    expect(screen.getByText("asr-export.csv")).toBeInTheDocument();
    expect(
      screen.queryByText(/only \.xlsx, \.xls or \.csv files are accepted/)
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /upload/i }));

    await waitFor(() => {
      expect(apiUpload).toHaveBeenCalledWith(
        "/imports/batch/1",
        [file],
        "files"
      );
    });
    expect(await screen.findByText("Import Complete")).toBeInTheDocument();
  });

  it("rejects a non-spreadsheet file with the updated three-extension message", async () => {
    const { container } = renderASRImport();
    await waitForProgramReady();

    const file = makeFile("not-a-spreadsheet.pdf", "application/pdf");
    const input = container.querySelector(
      "input[type='file']"
    ) as HTMLInputElement;
    selectFilesBypassingAccept(input, [file]);

    expect(
      await screen.findByText(
        "not-a-spreadsheet.pdf - only .xlsx, .xls or .csv files are accepted."
      )
    ).toBeInTheDocument();
    expect(screen.queryByText(/^Selected:/)).not.toBeInTheDocument();
    expect(apiUpload).not.toHaveBeenCalled();
  });

  it("rejects the whole batch and names every invalid file when multiple files are selected", async () => {
    const { container } = renderASRImport();
    await waitForProgramReady();

    const goodFile = makeFile("asr-export.xlsx", "application/vnd.ms-excel");
    const badFile = makeFile("photo.png", "image/png");
    const input = container.querySelector(
      "input[type='file']"
    ) as HTMLInputElement;
    selectFilesBypassingAccept(input, [goodFile, badFile]);

    expect(
      await screen.findByText(
        "photo.png - only .xlsx, .xls or .csv files are accepted."
      )
    ).toBeInTheDocument();
    // A single invalid file in the batch clears the WHOLE selection, valid
    // file included — matches handleFileChange's all-or-nothing behavior.
    expect(screen.queryByText(/Selected:/)).not.toBeInTheDocument();
    expect(apiUpload).not.toHaveBeenCalled();
  });

  it("shows a message and makes no upload call when Upload is clicked with no files selected", async () => {
    renderASRImport();
    await waitForProgramReady();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /upload/i }));

    expect(
      await screen.findByText("Please select at least one file first.")
    ).toBeInTheDocument();
    expect(apiUpload).not.toHaveBeenCalled();
  });

  it("shows the ApiError's own message when the import call fails", async () => {
    vi.mocked(apiUpload).mockRejectedValueOnce(
      new ApiError(422, "Row 4: missing student number")
    );

    const { container } = renderASRImport();
    await waitForProgramReady();

    const file = makeFile("asr-export.xlsx", "application/vnd.ms-excel");
    const input = container.querySelector(
      "input[type='file']"
    ) as HTMLInputElement;
    const user = userEvent.setup();
    await user.upload(input, file);
    await user.click(screen.getByRole("button", { name: /upload/i }));

    expect(
      await screen.findByText("Row 4: missing student number")
    ).toBeInTheDocument();
  });

  it("shows a generic error message when the import call fails with a non-ApiError", async () => {
    vi.mocked(apiUpload).mockRejectedValueOnce(new Error("network down"));

    const { container } = renderASRImport();
    await waitForProgramReady();

    const file = makeFile("asr-export.xlsx", "application/vnd.ms-excel");
    const input = container.querySelector(
      "input[type='file']"
    ) as HTMLInputElement;
    const user = userEvent.setup();
    await user.upload(input, file);
    await user.click(screen.getByRole("button", { name: /upload/i }));

    expect(
      await screen.findByText("An unexpected error occurred during import.")
    ).toBeInTheDocument();
  });

  it("shows a message when no programme exists to import into", async () => {
    vi.mocked(apiFetch).mockReset();
    vi.mocked(apiFetch).mockResolvedValueOnce([]); // GET /programs/ -> empty

    renderASRImport();

    expect(
      await screen.findByText(
        "No programme found. Create a programme before importing."
      )
    ).toBeInTheDocument();
  });

  it("redirects away and never renders the upload UI for a non-admin role", async () => {
    render(
      <MemoryRouter initialEntries={["/asr-import"]}>
        <Routes>
          <Route path="/asr-import" element={<ASRImport role="committee_member" />} />
          <Route path="/dashboard" element={<p>Dashboard page</p>} />
        </Routes>
      </MemoryRouter>
    );

    // Sent to the dashboard instead
    expect(await screen.findByText("Dashboard page")).toBeInTheDocument();
    expect(
      screen.queryByText("Upload the latest ASR spreadsheet.", {
        exact: false,
      })
    ).not.toBeInTheDocument();
    expect(document.querySelector("input[type='file']")).toBeNull();
    // Nothing is requested from the backend for a role that can't import
    expect(apiFetch).not.toHaveBeenCalled();
    expect(apiUpload).not.toHaveBeenCalled();
  });
});
