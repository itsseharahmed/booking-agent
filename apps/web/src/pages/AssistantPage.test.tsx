import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MemoryRouter } from "react-router-dom";

import AssistantPage from "./AssistantPage";

// Must stay at the top level: vi.mock is hoisted above every import.
vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({
    token: "patient-test-token",
    authenticatedFetch: (input: string, init?: RequestInit) =>
      fetch(input, init),
    logout: vi.fn(),
  }),
}));

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AssistantPage", () => {
  it("shows the authenticated booking interface", () => {
    render(
      <MemoryRouter>
        <AssistantPage />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", {
        name: /let's find the right appointment/i,
      }),
    ).toBeInTheDocument();

    expect(screen.getByLabelText(/your message/i)).toBeInTheDocument();

    // an empty message cannot be sent
    expect(
      screen.getByRole("button", { name: /send message/i }),
    ).toBeDisabled();
  });

  it("sends authenticated chat requests", async () => {
    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        conversation_id: "test-conversation",
        response: "Which clinic would you prefer?",
        proposal: null,
      }),
    });

    vi.stubGlobal("fetch", mockFetch);

    render(
      <MemoryRouter>
        <AssistantPage />
      </MemoryRouter>,
    );

    fireEvent.change(screen.getByLabelText(/your message/i), {
      target: { value: "I want an eye exam" },
    });

    fireEvent.click(screen.getByRole("button", { name: /send message/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/which clinic would you prefer/i),
      ).toBeInTheDocument();
    });

    expect(mockFetch).toHaveBeenCalledWith(
      "/agent/chat",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ message: "I want an eye exam" }),
      }),
    );
  });

  it("cannot approve a proposal without backend validation", async () => {
    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        conversation_id: "test-conversation",
        response: "Please review the cancellation.",
        proposal: {
          action: "cancel",
          appointment_id: 42,
          requires_confirmation: true,
        },
      }),
    });

    vi.stubGlobal("fetch", mockFetch);

    render(
      <MemoryRouter>
        <AssistantPage />
      </MemoryRouter>,
    );

    fireEvent.change(screen.getByLabelText(/your message/i), {
      target: { value: "Cancel appointment 42" },
    });

    fireEvent.click(screen.getByRole("button", { name: /send message/i }));

    // the proposal must be validated by the backend before confirmation
    expect(
      await screen.findByRole("button", { name: /validate proposal/i }),
    ).toBeInTheDocument();

    expect(
      screen.queryByRole("button", { name: /confirm cancellation/i }),
    ).not.toBeInTheDocument();
  });
});