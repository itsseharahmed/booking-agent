import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { MemoryRouter } from "react-router-dom";

import AssistantPage from "./AssistantPage";

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({
    token: "patient-test-token",
    authenticatedFetch: (input: string, init?: RequestInit) =>
      fetch(input, init),
    logout: vi.fn(),
  }),
}));

const START = "2026-12-19T17:00:00+00:00";

const NAMES = {
  clinic_name: "Lawrence Optical",
  optometrist_name: "Shahina Shaikh",
  service_name: "Comprehensive Eye Exam",
};

function reply(body: unknown) {
  return { ok: true, status: 200, json: async () => body };
}

// the server's answers for one booking, start to finish
function bookingServer() {
  return vi.fn(async (path: string) => {
    if (path === "/agent/chat") {
      return reply({
        conversation_id: "conversation-1",
        response: "I've proposed Saturday 19 December at 12:00 PM.",
        proposal: {
          action: "book",
          clinic_id: 2,
          optometrist_id: 7,
          service_id: 5,
          start_at: START,
          requires_confirmation: true,
        },
      });
    }

    if (path === "/agent/confirmations/prepare") {
      return reply({
        confirmation_token: "token-1",
        action: "book",
        expires_in_seconds: 300,
        details: {
          clinic_id: 2,
          optometrist_id: 7,
          service_id: 5,
          ...NAMES,
          start_at: START,
          appointment_price: "95.00",
        },
      });
    }

    if (path.endsWith("/approve")) {
      return reply({ approved: true });
    }

    if (path.endsWith("/execute/book")) {
      return reply({
        appointment_id: 4321,
        clinic_id: 2,
        optometrist_id: 7,
        service_id: 5,
        ...NAMES,
        start_at: START,
        status: "booked",
        email_status: "sent",
      });
    }

    return { ok: false, status: 404, json: async () => ({}) };
  });
}

async function proposeAndValidate() {
  render(
    <MemoryRouter>
      <AssistantPage />
    </MemoryRouter>,
  );

  fireEvent.change(screen.getByLabelText(/your message/i), {
    target: { value: "Lawrence this Saturday at 12pm" },
  });
  fireEvent.click(screen.getByRole("button", { name: /send message/i }));
  fireEvent.click(
    await screen.findByRole("button", { name: /validate proposal/i }),
  );

  return screen.findByRole("heading", { name: /confirm appointment details/i });
}

beforeEach(() => {
  vi.stubGlobal("fetch", bookingServer());
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Reviewing a proposed appointment", () => {
  it("shows names, time and price, never ids", async () => {
    const heading = await proposeAndValidate();
    const panel = heading.closest("section") as HTMLElement;
    const terms = within(panel)
      .getAllByRole("term")
      .map((term) => term.textContent);

    expect(terms).toEqual([
      "Service",
      "Clinic",
      "Optometrist",
      "Date and time",
      "Price",
    ]);

    expect(within(panel).getByText("Lawrence Optical")).toBeInTheDocument();
    expect(within(panel).getByText("Shahina Shaikh")).toBeInTheDocument();
    expect(
      within(panel).getByText("Comprehensive Eye Exam"),
    ).toBeInTheDocument();
    expect(within(panel).getByText("$95.00")).toBeInTheDocument();
    expect(within(panel).getByText(/December 19, 2026/)).toBeInTheDocument();

    expect(panel.textContent).not.toMatch(/\bid\b/i);
  });

  it("reports the booking by name, not by appointment id", async () => {
    await proposeAndValidate();

    fireEvent.click(
      screen.getByRole("button", { name: /approve exact details/i }),
    );
    fireEvent.click(
      await screen.findByRole("button", { name: /confirm booking/i }),
    );

    expect(
      await screen.findByText(
        /Comprehensive Eye Exam at Lawrence Optical on .*December 19, 2026/,
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Your appointment is booked.",
    );
    expect(document.body.textContent).not.toContain("4321");
  });
});