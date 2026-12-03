import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AdminClinicsPage from "./AdminClinicsPage";

const mockAdminFetch = vi.fn();
const mockLogout = vi.fn();

vi.mock("../auth/AdminAuthContext", () => ({
  useAdminAuth: () => ({
    adminFetch: mockAdminFetch,
    logout: mockLogout,
  }),
}));

const havenview = {
  id: 1,
  name: "HavenView Optics",
  address_line1: "123 Main Street",
  address_line2: null,
  city: "Scarborough",
  province: "ON",
  postal_code: "M1B 1A1",
  country: "CA",
  phone: "416-555-0100",
  timezone: "America/Toronto",
  is_active: true,
  appointment_price: "120.00",
};

const closed = {
  ...havenview,
  id: 2,
  name: "Lawrence Optical",
  city: "Toronto",
  is_active: false,
  appointment_price: "95.50",
};

beforeEach(() => {
  vi.clearAllMocks();

  mockAdminFetch.mockImplementation(async (path: string) => {
    if (path === "/clinics?active_only=false") {
      return { ok: true, json: async () => [havenview, closed] };
    }

    return { ok: false, status: 404, json: async () => ({}) };
  });
});

describe("Admin clinics", () => {
  it("lists clinics and marks the closed ones", async () => {
    render(<AdminClinicsPage />);

    expect(await screen.findByText("HavenView Optics")).toBeInTheDocument();
    expect(screen.getByText(/Toronto, ON — closed/)).toBeInTheDocument();
  });

  it("loads the selected clinic into the form", async () => {
    render(<AdminClinicsPage />);

    fireEvent.click(await screen.findByText("HavenView Optics"));

    expect(screen.getByLabelText("Address line 1")).toHaveValue(
      "123 Main Street",
    );
    expect(screen.getByLabelText("Appointment price")).toHaveValue("120.00");
    expect(
      screen.getByText("This clinic is open for bookings."),
    ).toBeInTheDocument();
  });

  it("saves details, sending blank optional fields as null", async () => {
    render(<AdminClinicsPage />);

    fireEvent.click(await screen.findByText("HavenView Optics"));

    fireEvent.change(screen.getByLabelText("Phone"), {
      target: { value: "   " },
    });

    mockAdminFetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    fireEvent.click(screen.getByRole("button", { name: "Save details" }));

    await waitFor(() => {
      expect(screen.getByText("Clinic details saved.")).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/clinics/1",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({
          name: "HavenView Optics",
          address_line1: "123 Main Street",
          address_line2: null,
          city: "Scarborough",
          province: "ON",
          postal_code: "M1B 1A1",
          country: "CA",
          phone: null,
        }),
      }),
    );
  });

  it("refuses to save details with a required field blank", async () => {
    render(<AdminClinicsPage />);

    fireEvent.click(await screen.findByText("HavenView Optics"));

    fireEvent.change(screen.getByLabelText("City"), { target: { value: "" } });

    mockAdminFetch.mockClear();

    fireEvent.click(screen.getByRole("button", { name: "Save details" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/City is required/i);
    });

    expect(mockAdminFetch).not.toHaveBeenCalled();
  });

  it("saves the price through its own endpoint", async () => {
    render(<AdminClinicsPage />);

    fireEvent.click(await screen.findByText("HavenView Optics"));

    fireEvent.change(screen.getByLabelText("Appointment price"), {
      target: { value: "135.50" },
    });

    mockAdminFetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    fireEvent.click(screen.getByRole("button", { name: "Save price" }));

    await waitFor(() => {
      expect(screen.getByText("Appointment price saved.")).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/clinics/1/appointment-price",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ appointment_price: "135.50" }),
      }),
    );
  });

  it("rejects a price that is not a plain amount", async () => {
    render(<AdminClinicsPage />);

    fireEvent.click(await screen.findByText("HavenView Optics"));

    fireEvent.change(screen.getByLabelText("Appointment price"), {
      target: { value: "$120" },
    });

    mockAdminFetch.mockClear();

    fireEvent.click(screen.getByRole("button", { name: "Save price" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/as a number/i);
    });

    expect(mockAdminFetch).not.toHaveBeenCalled();
  });

  it("closes a clinic for bookings", async () => {
    render(<AdminClinicsPage />);

    fireEvent.click(await screen.findByText("HavenView Optics"));

    mockAdminFetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    fireEvent.click(screen.getByRole("button", { name: "Close for bookings" }));

    await waitFor(() => {
      expect(screen.getByText(/closed for bookings\./)).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/clinics/1",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ is_active: false }),
      }),
    );
  });

  it("adds a clinic with the fixed timezone", async () => {
    render(<AdminClinicsPage />);

    fireEvent.click(await screen.findByText("Add a clinic"));

    for (const [label, value] of [
      ["Clinic name", "Third Location"],
      ["Address line 1", "9 Queen Street"],
      ["City", "Markham"],
      ["Province", "ON"],
      ["Postal code", "L3R 0B4"],
    ] as const) {
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
    }

    fireEvent.change(screen.getByLabelText("Appointment price"), {
      target: { value: "110" },
    });

    mockAdminFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ ...havenview, id: 3, name: "Third Location" }),
    });

    fireEvent.click(screen.getByRole("button", { name: "Add clinic" }));

    await waitFor(() => {
      expect(screen.getByText(/added "Third Location"/i)).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/clinics",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          name: "Third Location",
          address_line1: "9 Queen Street",
          address_line2: null,
          city: "Markham",
          province: "ON",
          postal_code: "L3R 0B4",
          country: "CA",
          phone: null,
          timezone: "America/Toronto",
          appointment_price: "110",
        }),
      }),
    );
  });

  it("reports a failed load", async () => {
    mockAdminFetch.mockImplementation(async () => ({
      ok: false,
      status: 500,
      json: async () => ({}),
    }));

    render(<AdminClinicsPage />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /unable to load clinics/i,
    );
  });
});
