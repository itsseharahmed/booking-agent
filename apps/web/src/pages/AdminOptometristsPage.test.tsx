import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AdminOptometristsPage from "./AdminOptometristsPage";

const mockAdminFetch = vi.fn();
const mockLogout = vi.fn();

vi.mock("../auth/AdminAuthContext", () => ({
  useAdminAuth: () => ({
    adminFetch: mockAdminFetch,
    logout: mockLogout,
  }),
}));

const shaikh = {
  id: 7,
  first_name: "Shahina",
  last_name: "Shaikh",
  license_number: "ON-12345",
  is_active: true,
};

const havenview = {
  id: 1,
  name: "HavenView Optics",
  address_line1: "123 Main Street",
  address_line2: null,
  city: "Scarborough",
  province: "ON",
  postal_code: "M1B 1A1",
  country: "CA",
  phone: null,
  timezone: "America/Toronto",
  is_active: true,
  appointment_price: "120.00",
};

const lawrence = {
  ...havenview,
  id: 2,
  name: "Lawrence Optical",
  is_active: false,
};

beforeEach(() => {
  vi.clearAllMocks();

  mockAdminFetch.mockImplementation(async (path: string) => {
    if (path === "/optometrists") {
      return { ok: true, json: async () => [shaikh] };
    }

    if (path === "/clinics?active_only=false") {
      return { ok: true, json: async () => [havenview, lawrence] };
    }

    if (path === "/optometrists/7/clinics") {
      return {
        ok: true,
        json: async () => [{ optometrist_id: 7, clinic_id: 1 }],
      };
    }

    return { ok: false, status: 404, json: async () => ({}) };
  });
});

describe("Admin optometrists", () => {
  it("lists optometrists with their booking status", async () => {
    render(<AdminOptometristsPage />);

    expect(await screen.findByText("Shahina Shaikh")).toBeInTheDocument();
    expect(screen.getByText("Taking appointments")).toBeInTheDocument();
  });

  it("shows which clinics are already assigned", async () => {
    render(<AdminOptometristsPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    // havenview is assigned, so its button offers removal
    expect(
      await screen.findByRole("button", { name: "Remove HavenView Optics" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Assign Lawrence Optical" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Lawrence Optical (closed)")).toBeInTheDocument();
  });

  it("will not assign a closed clinic", async () => {
    render(<AdminOptometristsPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    expect(
      await screen.findByRole("button", { name: "Assign Lawrence Optical" }),
    ).toBeDisabled();
  });

  it("saves edited details", async () => {
    render(<AdminOptometristsPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    fireEvent.change(await screen.findByLabelText("License number"), {
      target: { value: "ON-99999" },
    });

    mockAdminFetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    fireEvent.click(screen.getByRole("button", { name: "Save details" }));

    await waitFor(() => {
      expect(screen.getByText("Optometrist saved.")).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/optometrists/7",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({
          first_name: "Shahina",
          last_name: "Shaikh",
          license_number: "ON-99999",
        }),
      }),
    );
  });

  it("explains a refused removal instead of showing a status code", async () => {
    render(<AdminOptometristsPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    const remove = await screen.findByRole("button", {
      name: "Remove HavenView Optics",
    });

    mockAdminFetch.mockResolvedValueOnce({ ok: false, status: 409 });

    fireEvent.click(remove);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        /remove this clinic's shifts first/i,
      );
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/optometrists/7/clinics/1",
      expect.objectContaining({ method: "DELETE" }),
    );
  });

  it("adds an optometrist", async () => {
    render(<AdminOptometristsPage />);

    fireEvent.click(await screen.findByText("Add an optometrist"));

    fireEvent.change(screen.getByLabelText("First name"), {
      target: { value: "Jordan" },
    });
    fireEvent.change(screen.getByLabelText("Last name"), {
      target: { value: "Lee" },
    });

    mockAdminFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        ...shaikh,
        id: 8,
        first_name: "Jordan",
        last_name: "Lee",
      }),
    });

    fireEvent.click(screen.getByRole("button", { name: "Add optometrist" }));

    await waitFor(() => {
      expect(screen.getByText(/added Jordan Lee/i)).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/optometrists",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          first_name: "Jordan",
          last_name: "Lee",
          license_number: null,
        }),
      }),
    );
  });

  it("refuses to add without both names", async () => {
    render(<AdminOptometristsPage />);

    fireEvent.click(await screen.findByText("Add an optometrist"));

    fireEvent.change(screen.getByLabelText("First name"), {
      target: { value: "Jordan" },
    });

    mockAdminFetch.mockClear();

    fireEvent.click(screen.getByRole("button", { name: "Add optometrist" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        /both names are required/i,
      );
    });

    expect(mockAdminFetch).not.toHaveBeenCalled();
  });
});
