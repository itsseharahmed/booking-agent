import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import BookPage from "./BookPage";

const mockFetch = vi.fn();

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({ authenticatedFetch: mockFetch, logout: vi.fn() }),
}));

const EXAM = {
  id: 5,
  name: "Comprehensive Eye Exam",
  summary: "A full check of your eyes and vision.",
  description: null,
};

// Lawrence has a Saturday; HavenView is full this week
const SEARCH = {
  service_id: 5,
  service_name: "Comprehensive Eye Exam",
  from_date: "2026-12-15",
  to_date: "2026-12-21",
  clinics_searched: ["HavenView Optics", "Lawrence Optical"],
  options: [
    {
      clinic_id: 2,
      clinic_name: "Lawrence Optical",
      optometrist_id: 7,
      optometrist_name: "Shahina Shaikh",
      appointment_date: "2026-12-19",
      weekday: "Saturday",
      appointment_price: "95.00",
      openings: 2,
      first_time: "12:00 PM",
      last_time: "12:20 PM",
    },
  ],
};

// noon and 12:20 in Toronto
const NOON = "2026-12-19T17:00:00Z";
const DAY = {
  clinic_id: 2,
  optometrist_id: 7,
  service_id: 5,
  appointment_date: "2026-12-19",
  timezone: "America/Toronto",
  duration_minutes: 20,
  appointment_price: "95.00",
  slots: [
    { start: NOON, end: "2026-12-19T17:20:00Z" },
    { start: "2026-12-19T17:20:00Z", end: "2026-12-19T17:40:00Z" },
  ],
};

function reply(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

// what the next POST /appointments returns
let bookingReply: () => unknown;

function todayInToronto(): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Toronto",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

beforeEach(() => {
  vi.clearAllMocks();
  bookingReply = () => reply(201, { id: 4321, start_at: NOON });

  mockFetch.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === "/services?active_only=true") return reply(200, [EXAM]);
    if (path.startsWith("/availability/search?")) return reply(200, SEARCH);
    if (path.startsWith("/availability?")) return reply(200, DAY);
    if (path === "/appointments" && init?.method === "POST") {
      return bookingReply();
    }

    return reply(404, {});
  });
});

function renderPage() {
  render(
    <MemoryRouter>
      <BookPage />
    </MemoryRouter>,
  );
}

async function chooseExam() {
  fireEvent.change(await screen.findByLabelText("Service"), {
    target: { value: "5" },
  });
}

async function chooseSaturdayNoon() {
  await chooseExam();
  fireEvent.click(
    await screen.findByRole("button", { name: /Saturday, December 19/ }),
  );
  fireEvent.click(await screen.findByRole("button", { name: "12:00 PM" }));
}

function calls(prefix: string): string[] {
  return mockFetch.mock.calls
    .map(([path]) => path as string)
    .filter((path) => path.startsWith(prefix));
}

describe("Booking without the assistant", () => {
  it("shows openings at every clinic, including one that is full", async () => {
    renderPage();
    await chooseExam();

    expect(
      await screen.findByRole("heading", { name: "Lawrence Optical" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "HavenView Optics" }),
    ).toBeInTheDocument();
    expect(screen.getByText("No openings this week.")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Saturday, December 19/ }),
    ).toHaveTextContent("Shahina Shaikh · 2 openings, 12:00 PM to 12:20 PM");

    const search = new URLSearchParams(
      calls("/availability/search?")[0].split("?")[1],
    );
    expect(search.get("service_id")).toBe("5");
    expect(search.get("start_date")).toBe(todayInToronto());
    expect(search.get("days")).toBe("7");
  });

  it("loads the exact times for the chosen clinic and day", async () => {
    renderPage();
    await chooseExam();
    fireEvent.click(
      await screen.findByRole("button", { name: /Saturday, December 19/ }),
    );

    expect(
      await screen.findByRole("button", { name: "12:00 PM" }),
    ).toBeInTheDocument();

    const day = new URLSearchParams(calls("/availability?")[0].split("?")[1]);
    expect(Object.fromEntries(day)).toEqual({
      clinic_id: "2",
      optometrist_id: "7",
      service_id: "5",
      appointment_date: "2026-12-19",
    });
  });

  it("books the reviewed time at the price shown", async () => {
    renderPage();
    await chooseSaturdayNoon();

    expect(screen.getByText("$95.00")).toBeInTheDocument();
    expect(screen.getAllByText("Lawrence Optical").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Book appointment" }));

    expect(
      await screen.findByRole("heading", {
        name: "Your appointment is booked.",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        /Comprehensive Eye Exam at Lawrence Optical with Shahina Shaikh/,
      ),
    ).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("4321");

    const post = mockFetch.mock.calls.find(
      ([path, init]) =>
        path === "/appointments" && (init as RequestInit).method === "POST",
    );
    expect(post).toBeDefined();
    const sent = (post as [string, RequestInit])[1];
    expect(JSON.parse(sent.body as string)).toEqual({
      clinic_id: 2,
      optometrist_id: 7,
      service_id: 5,
      start_at: NOON,
      expected_price: "95.00",
    });
  });

  it("explains a refusal and shows fresh times", async () => {
    bookingReply = () =>
      reply(409, {
        detail: "Appointment price changed. New confirmation required.",
      });

    renderPage();
    await chooseSaturdayNoon();
    const before = calls("/availability?").length;

    fireEvent.click(screen.getByRole("button", { name: "Book appointment" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Appointment price changed. New confirmation required.",
    );
    await waitFor(() => {
      expect(calls("/availability?").length).toBe(before + 1);
    });
    expect(
      screen.queryByRole("heading", { name: "Your appointment is booked." }),
    ).not.toBeInTheDocument();
  });

  it("does not claim failure when the response is lost", async () => {
    bookingReply = () => {
      throw new TypeError("Failed to fetch");
    };

    renderPage();
    await chooseSaturdayNoon();
    fireEvent.click(screen.getByRole("button", { name: "Book appointment" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Check My appointments before trying again.",
    );
  });

  it("moves a week at a time, never before today", async () => {
    renderPage();
    await chooseExam();
    await screen.findByRole("heading", { name: "Lawrence Optical" });

    expect(
      screen.getByRole("button", { name: "Previous week" }),
    ).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Next week" }));

    await waitFor(() => {
      expect(calls("/availability/search?").length).toBe(2);
    });

    const next = new URLSearchParams(
      calls("/availability/search?")[1].split("?")[1],
    );
    const expected = new Date(`${todayInToronto()}T00:00:00Z`);
    expected.setUTCDate(expected.getUTCDate() + 7);
    expect(next.get("start_date")).toBe(expected.toISOString().slice(0, 10));
  });
});