import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import DashboardPage from "./DashboardPage";

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({
    authenticatedFetch: vi.fn(),
  }),
}));

vi.mock("../api/patient", () => ({
  patientApi: {
    appointments: vi.fn(),
    clinics: vi.fn(),
  },
}));

import { patientApi } from "../api/patient";

beforeEach(() => {
  vi.mocked(patientApi.appointments).mockResolvedValue([]);
  vi.mocked(patientApi.clinics).mockResolvedValue([]);
});

describe("Patient dashboard", () => {
  it("shows the empty appointment state", async () => {
    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>,
    );

    expect(
      await screen.findByText("No upcoming appointments."),
    ).toBeInTheDocument();

    expect(
      screen.getByRole("link", { name: /book an appointment/i }),
    ).toBeInTheDocument();
  });

  it("displays actual upcoming appointment data", async () => {
    vi.mocked(patientApi.appointments).mockResolvedValue([
      {
        id: 42,
        clinic_id: 1,
        optometrist_id: 1,
        service_id: 1,
        start_at: "2099-11-20T10:00:00-05:00",
        end_at: "2099-11-20T10:20:00-05:00",
        appointment_price: "95.00",
        status: "booked",
        cancelled_at: null,
        clinic_name: "Test Clinic",
        optometrist_name: "Shahina Shaikh",
        service_name: "Comprehensive Eye Exam",
      },
    ]);

    vi.mocked(patientApi.clinics).mockResolvedValue([
      {
        id: 1,
        name: "Test Clinic",
        address_line1: "123 Main Street",
        address_line2: null,
        city: "Toronto",
        province: "ON",
        postal_code: "M5V 2T6",
        country: "CA",
        phone: null,
        timezone: "America/Toronto",
        is_active: true,
        appointment_price: "120.00",
      },
    ]);

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>,
    );

    expect(
      await screen.findByText("Comprehensive Eye Exam with Shahina Shaikh"),
    ).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("#42");

    expect(screen.getByText("Test Clinic")).toBeInTheDocument();
    expect(screen.getByText("1 upcoming")).toBeInTheDocument();
  });
});