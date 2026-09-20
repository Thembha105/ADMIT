import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, it, expect, vi } from "vitest";

import Applicants from "./Applicants";

vi.mock("../api/client", async (importOriginal) => ({
    ...(await importOriginal<typeof import("../api/client")>()),
    apiFetch: vi.fn()
}));

import { apiFetch } from "../api/client";

describe("Applicants page", () => {

    it("displays applicants returned by the backend", async () => {

        vi.mocked(apiFetch)
            .mockResolvedValueOnce([
                {
                    id: 1,
                    name: "Test",
                    code: "CSC"
                }
            ])
            .mockResolvedValueOnce([
                {
                    id: 1,
                    student_number: "12345678",
                    first_name: "John",
                    last_name: "Smith",
                    source: "csc05",
                    institution: "UCT",
                    application_id: 1,
                    application_status: "applied",
                    decision_status: null,
                    average: 78,
                    marks_count: 4
                }
            ]);

        render(
            <MemoryRouter>
                <Applicants role="admin" />
            </MemoryRouter>
        );

        // "Loading" shows in both the subtitle and the table while waiting
        expect(
            screen.getAllByText(/loading/i).length
        ).toBeGreaterThan(0);

        await waitFor(() => {
            expect(
                screen.getByText("John")
            ).toBeInTheDocument();
        });

        expect(
            screen.getByText("Smith")
        ).toBeInTheDocument();

        expect(
            screen.getByText("12345678")
        ).toBeInTheDocument();

    });

});