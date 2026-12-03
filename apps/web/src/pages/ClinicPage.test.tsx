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
      appointment_price: "120.00",
    },
  ]);

  vi.mocked(patientApi.services).mockResolvedValue([]);
  vi.mocked(patientApi.clinicKnowledge).mockResolvedValue({
    clinic_id: 1,
    hours_info: "Thursdays 5:30 PM to 8:00 PM",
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

    expect(await screen.findByText("Test Clinic")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "View details" }));

    expect(await screen.findByText("Sun Life accepted")).toBeInTheDocument();

    expect(screen.getByText("Free parking")).toBeInTheDocument();

    // opening hours are the most asked question, so they are shown first
    expect(screen.getByText("Opening hours")).toBeInTheDocument();
    expect(
      screen.getByText("Thursdays 5:30 PM to 8:00 PM"),
    ).toBeInTheDocument();

    // fields the clinic has not filled in are omitted entirely
    expect(screen.queryByText("Accessibility")).not.toBeInTheDocument();
    expect(
      screen.queryByText("Information not available."),
    ).not.toBeInTheDocument();
  });

  it("explains an empty details panel instead of listing blanks", async () => {
    vi.mocked(patientApi.clinicKnowledge).mockResolvedValue({
      clinic_id: 1,
      hours_info: null,
      insurance_info: null,
      parking_info: null,
      accessibility_info: null,
      appointment_policy: null,
      additional_info: null,
    });

    render(
      <MemoryRouter>
        <ClinicsPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText("Test Clinic")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "View details" }));

    expect(
      await screen.findByText(/no additional information has been published/i),
    ).toBeInTheDocument();
  });
});
