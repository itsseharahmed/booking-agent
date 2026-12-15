import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import AdminBookingsPage from "./AdminBookingsPage";
import type { AdminAccess } from "../auth/useAdminAccess";

const mockAdminFetch = vi.fn();

vi.mock("../auth/AdminAuthContext", () => ({
  useAdminAuth: () => ({ adminFetch: mockAdminFetch, logout: vi.fn() }),
}));

const ownerAccess: AdminAccess = {
  ready: true,
  failed: false,
  isOwner: true,
  canManage: () => true,
};

const access = vi.hoisted(() => ({ current: null as AdminAccess | null }));

vi.mock("../auth/useAdminAccess", () => ({
  useAdminAccess: () => access.current,
}));

beforeEach(() => {
  access.current = ownerAccess;
});

afterEach(() => {
  access.current = ownerAccess;
});

const clinics = [
  { id: 1, name: "HavenView Optics", is_active: true },
  { id: 2, name: "Lawrence Optical", is_active: true },
];

// far enough ahead that "has it started?" is always no
const future = "2030-01-07T09:00:00-05:00";

function entry(overrides: Record<string, unknown> = {}) {
  return {
    id: 50,
    start_at: future,
    end_at: "2030-01-07T09:20:00-05:00",
    status: "booked",
    cancelled_at: null,
    appointment_price: "95.00",
    patient: {
      id: 40,
      first_name: "Amina",
      last_name: "Khan",
      phone: "4165550100",
      email: null,
    },
    optometrist_id: 7,
    optometrist_name: "Shahina Shaikh",
    service_name: "Eye exam",
    booked_by_staff: true,
    ...overrides,
  };
}

function respond(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

let appointments: ReturnType<typeof entry>[];
let cancelStatus: number;
let emailStatus: string;

beforeEach(() => {
  vi.clearAllMocks();
  appointments = [
    entry(),
    entry({
      id: 51,
      start_at: "2030-01-07T09:20:00-05:00",
      booked_by_staff: false,
      patient: {
        id: 41,
        first_name: "Online",
        last_name: "Patient",
        phone: null,
        email: "online@example.com",
      },
    }),
  ];
  cancelStatus = 200;
  emailStatus = "sent";

  mockAdminFetch.mockImplementation(
    async (path: string, init?: RequestInit) => {
      if (path === "/clinics?active_only=false") return respond(200, clinics);

      if (path.startsWith("/admin/appointments?")) {
        const clinicId = Number(
          new URLSearchParams(path.split("?")[1]).get("clinic_id"),
        );
        const clinic = clinics.find((item) => item.id === clinicId);

        return respond(200, {
          clinic_id: clinicId,
          clinic_name: clinic?.name ?? "",
          date: "2030-01-07",
          appointments,
        });
      }

      if (path === "/admin/appointments/50/cancel" && init?.method === "POST") {
        if (cancelStatus === 200) {
          appointments = appointments.map((item) =>
            item.id === 50 ? { ...item, status: "cancelled" } : item,
          );
        }

        return respond(cancelStatus, { email_status: emailStatus });
      }

      return respond(404, {});
    },
  );
});

describe("Admin appointments", () => {
  it("lists the day with who booked each appointment", async () => {
    render(<AdminBookingsPage />);

    expect(await screen.findByText("Amina Khan")).toBeInTheDocument();
    expect(screen.getByText("(416) 555-0100")).toBeInTheDocument();
    expect(screen.getByText("Front desk")).toBeInTheDocument();
    expect(screen.getByText("Online")).toBeInTheDocument();
    expect(screen.getByText(/2 booked/)).toBeInTheDocument();
  });

  it("asks for the first clinic this admin manages", async () => {
    access.current = {
      ready: true,
      failed: false,
      isOwner: false,
      canManage: (clinicId) => clinicId === 2,
    };

    render(<AdminBookingsPage />);

    await screen.findByText("Amina Khan");

    expect(mockAdminFetch).toHaveBeenCalledWith(
      expect.stringContaining("/admin/appointments?clinic_id=2&"),
    );
    expect(
      screen.queryByRole("option", { name: "HavenView Optics" }),
    ).not.toBeInTheDocument();
  });

  it("cancels only after confirming, then shows it cancelled", async () => {
    render(<AdminBookingsPage />);

    fireEvent.click(
      await screen.findByRole("button", { name: /^Cancel Amina Khan/ }),
    );

    // nothing is sent until the second click
    expect(mockAdminFetch).not.toHaveBeenCalledWith(
      "/admin/appointments/50/cancel",
      expect.anything(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Confirm cancel" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      /Cancelled Amina Khan's appointment/,
    );
    await waitFor(() => {
      expect(screen.getByText("Cancelled")).toBeInTheDocument();
    });
  });

  it.each([
    ["sent", "The patient was emailed."],
    ["no_email", "No email on file. Let the patient know."],
    [
      "failed",
      "The cancellation email could not be sent. Let the patient know.",
    ],
  ])("tells the desk when the email was %s", async (status, note) => {
    emailStatus = status;

    render(<AdminBookingsPage />);

    fireEvent.click(
      await screen.findByRole("button", { name: /^Cancel Amina Khan/ }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Confirm cancel" }));

    expect(await screen.findByRole("status")).toHaveTextContent(note);
  });

  it("explains a refused cancellation", async () => {
    cancelStatus = 409;

    render(<AdminBookingsPage />);

    fireEvent.click(
      await screen.findByRole("button", { name: /^Cancel Amina Khan/ }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Confirm cancel" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /already started or was already cancelled/i,
    );
  });

  it("offers no cancel button for an appointment that has started", async () => {
    appointments = [entry({ start_at: "2020-01-06T09:00:00-05:00" })];

    render(<AdminBookingsPage />);

    expect(await screen.findByText("Amina Khan")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /^Cancel Amina Khan/ }),
    ).not.toBeInTheDocument();
  });

  it("moves to the next day", async () => {
    render(<AdminBookingsPage />);

    await screen.findByText("Amina Khan");
    fireEvent.change(screen.getByLabelText("Date"), {
      target: { value: "2030-01-07" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Next day" }));

    await waitFor(() => {
      expect(mockAdminFetch).toHaveBeenCalledWith(
        expect.stringContaining("date=2030-01-08"),
      );
    });
  });

  it("hides cancelled appointments when asked", async () => {
    render(<AdminBookingsPage />);

    await screen.findByText("Amina Khan");
    fireEvent.click(screen.getByLabelText("Show cancelled"));

    await waitFor(() => {
      expect(mockAdminFetch).toHaveBeenCalledWith(
        expect.stringContaining("include_cancelled=false"),
      );
    });
  });
});