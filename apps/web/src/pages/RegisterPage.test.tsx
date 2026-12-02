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
    const mockFetch = vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 201,
        json: async () => ({ id: 1 }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({ access_token: "test-jwt" }),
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

    fireEvent.click(
      screen.getByRole("button", { name: "Create account" }),
    );

    await waitFor(() => {
      expect(
        screen.getByRole("heading", {
          name: /a simpler way to manage your eye care/i,
        }),
      ).toBeInTheDocument();
    });

    expect(mockFetch).toHaveBeenCalledTimes(2);
    expect(mockFetch).toHaveBeenNthCalledWith(
      1,
      "/auth/register",
      expect.objectContaining({ method: "POST" }),
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      2,
      "/auth/login",
      expect.objectContaining({ method: "POST" }),
    );
  });
});