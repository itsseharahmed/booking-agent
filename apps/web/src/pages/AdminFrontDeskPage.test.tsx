import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import AdminFrontDeskPage from "./AdminFrontDeskPage";
import type { AdminAccess } from "../auth/useAdminAccess";
import { formatPhone } from "../lib/phone";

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

const havenview = { id: 1, name: "HavenView Optics", is_active: true };
const lawrence = { id: 2, name: "Lawrence Optical", is_active: true };
const shaikh = {
  id: 7,
  first_name: "Shahina",
  last_name: "Shaikh",
  is_active: true,
};
const exam = { id: 3, name: "Eye exam" };

const amina = {
  id: 40,
  first_name: "Amina",
  last_name: "Khan",
  phone: "4165550100",
  email: null,
  has_account: false,
};

// 9:00 in Toronto, as the availability endpoint returns it
const nineAm = {
  start: "2027-01-04T09:00:00-05:00",
  end: "2027-01-04T09:20:00-05:00",
};

function respond(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

let bookingStatus: number;
let emailStatus: string | undefined;

beforeEach(() => {
  vi.clearAllMocks();
  bookingStatus = 201;
  emailStatus = "sent";

  mockAdminFetch.mockImplementation(
    async (path: string, init?: RequestInit) => {
      if (path === "/clinics?active_only=true") {
        return respond(200, [havenview, lawrence]);
      }
      if (path === "/optometrists") return respond(200, [shaikh]);
      if (path === "/services?active_only=true") return respond(200, [exam]);
      if (path.startsWith("/admin/patients?q=")) return respond(200, [amina]);

      if (path === "/admin/patients" && init?.method === "POST") {
        return respond(201, { ...amina, id: 41, first_name: "New" });
      }

      if (path === "/schedules?clinic_id=1&active_only=true") {
        return respond(200, [{ optometrist_id: 7, clinic_id: 1 }]);
      }

      if (path.startsWith("/availability?")) {
        return respond(200, { slots: [nineAm] });
      }

      if (path === "/admin/appointments" && init?.method === "POST") {
        return respond(bookingStatus, { id: 99, email_status: emailStatus });
      }

      return respond(404, {});
    },
  );
});

async function choosePatient() {
  fireEvent.change(await screen.findByLabelText("Name or phone number"), {
    target: { value: "555-01" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  fireEvent.click(await screen.findByText("Amina Khan"));
}

async function chooseAppointment() {
  fireEvent.change(screen.getByLabelText("Clinic"), {
    target: { value: "1" },
  });
  await screen.findByRole("option", { name: "Shahina Shaikh" });
  fireEvent.change(screen.getByLabelText("Optometrist"), {
    target: { value: "7" },
  });
  fireEvent.change(screen.getByLabelText("Service"), {
    target: { value: "3" },
  });
  fireEvent.change(screen.getByLabelText("Date"), {
    target: { value: "2027-01-04" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show available times" }));
  fireEvent.click(await screen.findByRole("button", { name: "9:00 a.m." }));
}

describe("Phone numbers", () => {
  it("formats ten digits for reading aloud", () => {
    expect(formatPhone("4165550100")).toBe("(416) 555-0100");
    expect(formatPhone(null)).toBe("");
  });
});

describe("Front desk", () => {
  it("finds a returning patient by part of their number", async () => {
    render(<AdminFrontDeskPage />);

    await choosePatient();

    expect(await screen.findByText(/\(416\) 555-0100/)).toBeInTheDocument();
    expect(mockAdminFetch).toHaveBeenCalledWith("/admin/patients?q=555-01");
  });

  it("adds a new patient with no email", async () => {
    render(<AdminFrontDeskPage />);

    fireEvent.click(await screen.findByRole("button", { name: "New patient" }));
    fireEvent.change(screen.getByLabelText("First name"), {
      target: { value: "New" },
    });
    fireEvent.change(screen.getByLabelText("Last name"), {
      target: { value: "Khan" },
    });
    fireEvent.change(screen.getByLabelText("Phone"), {
      target: { value: "416 555 0100" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add patient" }));

    expect(
      await screen.findByRole("button", { name: "Change patient" }),
    ).toBeInTheDocument();
    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/admin/patients",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          first_name: "New",
          last_name: "Khan",
          phone: "416 555 0100",
          email: null,
        }),
      }),
    );
  });

  it("books the chosen time and clears the patient for the next call", async () => {
    render(<AdminFrontDeskPage />);

    await choosePatient();
    await chooseAppointment();

    fireEvent.click(screen.getByRole("button", { name: /^Book 9:00 a\.m\./ }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      /Booked Amina Khan .* at 9:00 a\.m\. with Shahina Shaikh at HavenView Optics/,
    );
    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/admin/appointments",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          patient_id: 40,
          clinic_id: 1,
          optometrist_id: 7,
          service_id: 3,
          start_at: nineAm.start,
        }),
      }),
    );
    // the next booking starts from search, never from the last patient
    expect(screen.getByLabelText("Name or phone number")).toHaveValue("");
  });

  it.each([
    ["sent", "A confirmation was emailed to the patient."],
    ["no_email", "No email on file. Give the patient the details now."],
    [
      "failed",
      "The confirmation email could not be sent. Give the patient the details now.",
    ],
  ])("tells the desk when the email was %s", async (status, note) => {
    emailStatus = status;

    render(<AdminFrontDeskPage />);

    await choosePatient();
    await chooseAppointment();

    fireEvent.click(screen.getByRole("button", { name: /^Book 9:00 a\.m\./ }));

    expect(await screen.findByRole("status")).toHaveTextContent(note);
  });

  it("still confirms the booking when the server says nothing about email", async () => {
    emailStatus = undefined;

    render(<AdminFrontDeskPage />);

    await choosePatient();
    await chooseAppointment();

    fireEvent.click(screen.getByRole("button", { name: /^Book 9:00 a\.m\./ }));

    const notice = await screen.findByRole("status");

    expect(notice).toHaveTextContent(/Booked Amina Khan/);
    expect(notice).not.toHaveTextContent(/email/i);
  });

  it("explains a time taken while on the phone", async () => {
    bookingStatus = 409;

    render(<AdminFrontDeskPage />);

    await choosePatient();
    await chooseAppointment();

    fireEvent.click(screen.getByRole("button", { name: /^Book 9:00 a\.m\./ }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/just taken/i);
    });
    // the patient stays chosen so another time can be picked
    expect(
      screen.getByRole("button", { name: "Change patient" }),
    ).toBeInTheDocument();
  });

  it("offers staff only the clinics they manage", async () => {
    access.current = {
      ready: true,
      failed: false,
      isOwner: false,
      canManage: (clinicId) => clinicId === 2,
    };

    render(<AdminFrontDeskPage />);

    await choosePatient();

    expect(
      screen.getByRole("option", { name: "Lawrence Optical" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("option", { name: "HavenView Optics" }),
    ).not.toBeInTheDocument();
  });

  it("asks for a patient before showing booking choices", async () => {
    render(<AdminFrontDeskPage />);

    expect(
      await screen.findByText("Choose or add a patient first."),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Clinic")).not.toBeInTheDocument();
  });
});