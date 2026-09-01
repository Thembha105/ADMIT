//MemoryRouter used to test useNavigate()
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";
import { describe, it, expect, vi } from "vitest";

import Login from "./Login";


// Helper component to check the current URL
function LocationDisplay() {
    const location = useLocation();

    return <div data-testid="location">{location.pathname}</div>;
}


describe("Login", () => {

    it("allows an administrator to log in", () => {

        const onLogin = vi.fn();

        render(
            <MemoryRouter initialEntries={["/"]}>

                <Routes>

                    <Route
                        path="/"
                        element={<Login onLogin={onLogin} />}
                    />

                    <Route
                        path="/dashboard"
                        element={<LocationDisplay />}
                    />

                </Routes>

            </MemoryRouter>
        );


        // Find the input fields
        const emailInput = screen.getByPlaceholderText("Enter your email");
        const passwordInput = screen.getByPlaceholderText("Enter your password");


        // Enter administrator credentials
        fireEvent.change(emailInput, {
            target: { value: "admin@admit.com" }
        });

        fireEvent.change(passwordInput, {
            target: { value: "admin123" }
        });


        // Click Sign in
        fireEvent.click(
            screen.getByRole("button", { name: "Sign in" })
        );


        // Check that the correct role was passed to onLogin
        expect(onLogin).toHaveBeenCalledWith("admin");


        // Check that the user was redirected to the dashboard
        expect(screen.getByTestId("location")).toHaveTextContent("/dashboard");

    });

    it("allows a convenor to log in", () => {

    const onLogin = vi.fn();

    render(
        <MemoryRouter initialEntries={["/"]}>

            <Routes>

                <Route
                    path="/"
                    element={<Login onLogin={onLogin} />}
                />

                <Route
                    path="/dashboard"
                    element={<LocationDisplay />}
                />

            </Routes>

        </MemoryRouter>
    );


    const emailInput = screen.getByPlaceholderText("Enter your email");
    const passwordInput = screen.getByPlaceholderText("Enter your password");


        fireEvent.change(emailInput, {
            target: { value: "convenor@admit.com" }
        });

        fireEvent.change(passwordInput, {
            target: { value: "convenor123" }
        });


        fireEvent.click(
            screen.getByRole("button", { name: "Sign in" })
        );


        expect(onLogin).toHaveBeenCalledWith("convenor");

        expect(screen.getByTestId("location"))
            .toHaveTextContent("/dashboard");

    });

    it("allows a committee member to log in", () => {

    const onLogin = vi.fn();

    render(
        <MemoryRouter initialEntries={["/"]}>

            <Routes>

                <Route
                    path="/"
                    element={<Login onLogin={onLogin} />}
                />

                <Route
                    path="/dashboard"
                    element={<LocationDisplay />}
                />

            </Routes>

        </MemoryRouter>
    );


    const emailInput = screen.getByPlaceholderText("Enter your email");
    const passwordInput = screen.getByPlaceholderText("Enter your password");


        fireEvent.change(emailInput, {
            target: { value: "committee@admit.com" }
        });

        fireEvent.change(passwordInput, {
            target: { value: "committee123" }
        });


        fireEvent.click(
            screen.getByRole("button", { name: "Sign in" })
        );


        expect(onLogin).toHaveBeenCalledWith("committee");

        expect(screen.getByTestId("location"))
            .toHaveTextContent("/dashboard");

    });

    it("rejects incorrect credentials", () => {

    const onLogin = vi.fn();

    const alertMock = vi
        .spyOn(window, "alert")
        .mockImplementation(() => {});


    render(
        <MemoryRouter initialEntries={["/"]}>

            <Routes>

                <Route
                    path="/"
                    element={<Login onLogin={onLogin} />}
                />

                <Route
                    path="/dashboard"
                    element={<LocationDisplay />}
                />

            </Routes>

        </MemoryRouter>
    );


    const emailInput = screen.getByPlaceholderText("Enter your email");
    const passwordInput = screen.getByPlaceholderText("Enter your password");


        fireEvent.change(emailInput, {
            target: { value: "wrong@email.com" }
        });

        fireEvent.change(passwordInput, {
            target: { value: "wrongpassword" }
        });


        fireEvent.click(
            screen.getByRole("button", { name: "Sign in" })
        );


        expect(alertMock)
            .toHaveBeenCalledWith("Incorrect email or password");

        expect(onLogin)
            .not.toHaveBeenCalled();


        alertMock.mockRestore();

    }); 

});