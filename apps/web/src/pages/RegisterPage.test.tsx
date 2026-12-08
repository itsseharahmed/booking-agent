import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";

describe("Patient registration", () => {
  beforeEach(() => {
    window.history.replaceState({}, "", "/register");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("registers and signs in a new patient", async () => {
    const calls: string[] = [];

    // registration is followed by login, then by the dashboard's data load
    const mockFetch = vi.fn((input: string, init?: RequestInit) => {
      calls.push(input);

      // both providers mount, so each asks for a session first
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
      if (input.startsWith("/auth/register")) {
        return Promise.resolve({
          ok: true,
          status: 201,
          json: async () => ({ id: 1 }),
        });
      }

      if (input.startsWith("/auth/login")) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({ access_token: "test-jwt" }),
        });
      }

      if (input.startsWith("/appointments") || input.startsWith("/clinics")) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => [],
        });
      }

      return Promise.reject(
        new Error(`Unexpected request: ${input} ${String(init?.method)}`),
      );
    });

    vi.stubGlobal("fetch", mockFetch);

    render(<App />);

    fireEvent.change(screen.getByLabelText("First name"), {
      target: { value: "Alex" },
    });
    fireEvent.change(screen.getByLabelText("Last name"), {
      target: { value: "Taylor" },
    });
    fireEvent.change(screen.getByLabelText("Email address"), {
      target: { value: "alex@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "securepassword123" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    await waitFor(() => {
      expect(
        screen.getByRole("heading", {
          name: /your eye care, all in one place/i,
        }),
      ).toBeInTheDocument();
    });

    // ignore the session-restore calls both providers make on mount
    const authCalls = calls.filter(
      (path) =>
        !path.endsWith("/auth/refresh") && !path.endsWith("/auth/logout"),
    );

    expect(authCalls[0]).toBe("/auth/register");
    expect(authCalls[1]).toBe("/auth/login");

    expect(mockFetch).toHaveBeenCalledWith(
      "/auth/register",
      expect.objectContaining({ method: "POST" }),
    );
    expect(mockFetch).toHaveBeenCalledWith(
      "/auth/login",
      expect.objectContaining({ method: "POST" }),
    );
  });
});
