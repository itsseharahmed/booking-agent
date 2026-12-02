
import {
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import {
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";

import AppointmentsPage from "./AppointmentsPage";
import { patientApi } from "../api/patient";

const authenticatedFetch = vi.fn();

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({
    authenticatedFetch,
  }),
}));

vi.mock("../api/patient", () => ({
  patientApi: {
    appointments: vi.fn(),
    clinics: vi.fn(),
    services: vi.fn(),
  },
}));

const appointment = {
  id: 42,
  clinic_id: 1,
  optometrist_id: 1,
  service_id: 1,
  start_at: "2099-11-20T10:00:00-05:00",
  end_at: "2099-11-20T10:20:00-05:00",
  appointment_price: "95.00",
  status: "booked" as const,
  cancelled_at: null,
};

beforeEach(() => {
  vi.clearAllMocks();

  vi.mocked(patientApi.appointments).mockResolvedValue([
    appointment,
  ]);
  vi.mocked(patientApi.clinics).mockResolvedValue([]);
  vi.mocked(patientApi.services).mockResolvedValue([]);
});

function renderPage() {
  return render(
    <MemoryRouter>
      <AppointmentsPage />
    </MemoryRouter>,
  );
}

describe("AppointmentsPage", () => {
  it("shows upcoming appointments from the API", async () => {
    renderPage();

    expect(
      await screen.findByText("APPOINTMENT #42"),
    ).toBeInTheDocument();

    expect(
      screen.getByRole("button", {
        name: "Cancel appointment",
      }),
    ).toBeInTheDocument();
  });

  it("requires approval before cancellation execution", async () => {
    authenticatedFetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          confirmation_token: "test-cancel-token",
          action: "cancel",
          expires_in_seconds: 300,
          details: { appointment_id: 42 },
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ approved: true }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          appointment_id: 42,
          status: "cancelled",
          cancelled_at: null,
        }),
      });

    renderPage();

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Cancel appointment",
      }),
    );

    expect(
      await screen.findByRole("button", {
        name: "Approve cancellation",
      }),
    ).toBeInTheDocument();

    expect(authenticatedFetch).toHaveBeenCalledTimes(1);

    fireEvent.click(
      screen.getByRole("button", {
        name: "Approve cancellation",
      }),
    );

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Confirm cancellation",
      }),
    );

    await waitFor(() => {
      expect(
        screen.getByText("Appointment #42 was cancelled."),
      ).toBeInTheDocument();
    });

    expect(authenticatedFetch).toHaveBeenCalledTimes(3);

    expect(authenticatedFetch).toHaveBeenNthCalledWith(
      3,
      "/agent/confirmations/test-cancel-token/execute/cancel",
      expect.objectContaining({ method: "POST" }),
    );
  });
});
