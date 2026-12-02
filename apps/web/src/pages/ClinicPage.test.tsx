import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ClinicsPage from "./ClinicsPage";

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({
    authenticatedFetch: vi.fn(),
  }),
}));

vi.mock("../api/patient", () => ({
  patientApi: {
    clinics: vi.fn(),
    services: vi.fn(),
    clinicKnowledge: vi.fn(),
  },
}));

import { patientApi } from "../api/patient";

beforeEach(() => {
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
      phone: "416-555-0100",
      timezone: "America/Toronto",
      is_active: true,
    },
  ]);

  vi.mocked(patientApi.services).mockResolvedValue([]);
  vi.mocked(patientApi.clinicKnowledge).mockResolvedValue({
    clinic_id: 1,
    insurance_info: "Sun Life accepted",
    parking_info: "Free parking",
    accessibility_info: null,
    appointment_policy: null,
    additional_info: null,
  });
});

describe("Clinic directory", () => {
  it("shows real clinic information", async () => {
    render(
      <MemoryRouter>
        <ClinicsPage />
      </MemoryRouter>,
    );

    expect(
      await screen.findByText("Test Clinic"),
    ).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "View details" }),
    );

    expect(
      await screen.findByText("Sun Life accepted"),
    ).toBeInTheDocument();

    expect(screen.getByText("Free parking")).toBeInTheDocument();
  });
});