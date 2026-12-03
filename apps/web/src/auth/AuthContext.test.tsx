import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AuthProvider, useAuth } from "./AuthContext";

function TestSession() {
  const { token, login, authenticatedFetch } = useAuth();

  return (
    <div>
      <span>{token ? "Signed in" : "Signed out"}</span>

      <button
        onClick={() => void login("patient@example.com", "password123456")}
      >
        Login
      </button>

      <button
        onClick={() =>
          void authenticatedFetch("/agent/chat").catch(() => undefined)
        }
      >
        Check session
      </button>
    </div>
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Session handling", () => {
  it("signs out after an authenticated API returns 401", async () => {
    const mockFetch = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ access_token: "test-jwt" }),
      })
      .mockResolvedValueOnce({
        ok: false,
        status: 401,
      });

    vi.stubGlobal("fetch", mockFetch);

    render(
      <AuthProvider>
        <TestSession />
      </AuthProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Login" }));

    await waitFor(() => {
      expect(screen.getByText("Signed in")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Check session" }));

    await waitFor(() => {
      expect(screen.getByText("Signed out")).toBeInTheDocument();
    });
  });
});
