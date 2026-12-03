import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AdminServicesPage from "./AdminServicesPage";

const mockAdminFetch = vi.fn();
const mockLogout = vi.fn();

vi.mock("../auth/AdminAuthContext", () => ({
  useAdminAuth: () => ({
    adminFetch: mockAdminFetch,
    logout: mockLogout,
  }),
}));

beforeEach(() => {
  vi.clearAllMocks();

  mockAdminFetch.mockImplementation(async (path: string) => {
    if (path === "/services?active_only=false") {
      return {
        ok: true,
        json: async () => [
          {
            id: 5,
            name: "Diabetic Eye Exam",
            summary: "Eye screening for patients living with diabetes.",
            description: "A diabetic eye exam looks for retinal changes.",
            is_active: true,
          },
          {
            id: 9,
            name: "Retired Test Service",
            summary: null,
            description: null,
            is_active: false,
          },
        ],
      };
    }

    return { ok: false, status: 404, json: async () => ({}) };
  });
});

describe("Admin services", () => {
  it("loads active and inactive services", async () => {
    render(<AdminServicesPage />);

    expect(
      await screen.findByDisplayValue("Diabetic Eye Exam"),
    ).toBeInTheDocument();

    expect(
      screen.getByDisplayValue("Retired Test Service"),
    ).toBeInTheDocument();

    // the label states whether a service is bookable
    expect(screen.getByText("Offered")).toBeInTheDocument();
    expect(screen.getByText("Not offered")).toBeInTheDocument();
  });

  it("saves both description lengths", async () => {
    render(<AdminServicesPage />);

    const summary = await screen.findByLabelText("One-line summary", {
      selector: "#summary-5",
    });

    fireEvent.change(summary, {
      target: { value: "Annual screening for diabetes." },
    });

    mockAdminFetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);

    await waitFor(() => {
      expect(
        screen.getByText(/saved "Diabetic Eye Exam"/i),
      ).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/services/5",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({
          name: "Diabetic Eye Exam",
          summary: "Annual screening for diabetes.",
          description: "A diabetic eye exam looks for retinal changes.",
        }),
      }),
    );
  });

  it("stops offering a service without deleting it", async () => {
    render(<AdminServicesPage />);

    await screen.findByDisplayValue("Diabetic Eye Exam");

    mockAdminFetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    fireEvent.click(screen.getByRole("button", { name: "Stop offering" }));

    await waitFor(() => {
      expect(screen.getByText(/no longer offered/i)).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/services/5",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ is_active: false }),
      }),
    );
  });

  it("offers an inactive service again", async () => {
    render(<AdminServicesPage />);

    await screen.findByDisplayValue("Retired Test Service");

    mockAdminFetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    fireEvent.click(screen.getByRole("button", { name: "Offer again" }));

    await waitFor(() => {
      expect(screen.getByText(/now bookable/i)).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/services/9",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ is_active: true }),
      }),
    );
  });

  it("adds a service, sending blank fields as null", async () => {
    render(<AdminServicesPage />);

    fireEvent.change(await screen.findByLabelText("Name"), {
      target: { value: "  Contact Lens Fitting  " },
    });

    mockAdminFetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    fireEvent.click(screen.getByRole("button", { name: "Add service" }));

    await waitFor(() => {
      expect(
        screen.getByText(/added "Contact Lens Fitting"/i),
      ).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/services",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          name: "Contact Lens Fitting",
          summary: null,
          description: null,
        }),
      }),
    );
  });

  it("refuses to add a service with no name", async () => {
    render(<AdminServicesPage />);

    await screen.findByDisplayValue("Diabetic Eye Exam");

    mockAdminFetch.mockClear();

    fireEvent.click(screen.getByRole("button", { name: "Add service" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/needs a name/i);
    });

    expect(mockAdminFetch).not.toHaveBeenCalled();
  });

  it("reports a failed save", async () => {
    render(<AdminServicesPage />);

    await screen.findByDisplayValue("Diabetic Eye Exam");

    mockAdminFetch.mockResolvedValueOnce({ ok: false, status: 409 });

    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/409/);
    });
  });
});
