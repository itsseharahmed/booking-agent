import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";

// The dashboard loads appointments and clinics after sign-in, so the
// stub must answer each path with the shape that endpoint returns.
function createFetchStub() {
  return vi.fn((input: string) => {
    // both providers mount, so each asks for a session first; 401 is
    // the normal answer for a visitor who has not signed in
    if (input.endsWith("/auth/refresh")) {
      return Promise.resolve({
        ok: false,
        status: 401,
        json: async () => ({}),
      });
    }

    if (input.endsWith("/auth/logout")) {
      return Promise.resolve({ ok: true, status: 204 });
    }
    if (input.startsWith("/auth/login")) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({ access_token: "test-patient-jwt" }),
      });
    }

    if (input.startsWith("/appointments")) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => [],
      });
    }

    if (input.startsWith("/clinics")) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => [],
      });
    }

    return Promise.reject(new Error(`Unexpected request: ${input}`));
  });
}

describe("Authenticated application routing", () => {
  beforeEach(() => {
    window.history.replaceState({}, "", "/");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("redirects unauthenticated patients to login", async () => {
    vi.stubGlobal("fetch", createFetchStub());

    render(<App />);

    expect(
      await screen.findByRole("heading", { name: /welcome back/i }),
    ).toBeInTheDocument();
  });

  it("logs in and displays the patient dashboard", async () => {
    vi.stubGlobal("fetch", createFetchStub());

    render(<App />);
    // the login form only appears once the session check has resolved
    await screen.findByRole("heading", { name: /welcome back/i });
    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: "patient@example.com" },
    });

    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: "test-password" },
    });

    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => {
      expect(
        screen.getByRole("heading", {
          name: /your eye care, all in one place/i,
        }),
      ).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /sign out/i }));

    expect(
      screen.getByRole("heading", { name: /welcome back/i }),
    ).toBeInTheDocument();
  });
});
