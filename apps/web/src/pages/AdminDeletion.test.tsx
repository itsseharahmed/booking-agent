import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import AdminClinicsPage from "./AdminClinicsPage";
import AdminOptometristsPage from "./AdminOptometristsPage";
import AdminServicesPage from "./AdminServicesPage";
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

const shaikh = {
  id: 7,
  first_name: "Shahina",
  last_name: "Shaikh",
  license_number: null,
  is_active: true,
};

const fitting = {
  id: 5,
  name: "Contact Lens Fitting",
  summary: null,
  description: null,
  is_active: true,
};

function respond(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

// what the server says to the next DELETE
let deleteStatus: number;
let deleteDetail: string | undefined;
// records still listed; a successful delete removes them
let clinics: (typeof havenview)[];
let optometrists: (typeof shaikh)[];
let services: (typeof fitting)[];

beforeEach(() => {
  vi.clearAllMocks();
  access.current = ownerAccess;
  deleteStatus = 204;
  deleteDetail = undefined;
  clinics = [havenview];
  optometrists = [shaikh];
  services = [fitting];

  mockAdminFetch.mockImplementation(
    async (path: string, init?: RequestInit) => {
      if (init?.method === "DELETE") {
        if (deleteStatus === 204) {
          clinics = clinics.filter((item) => path !== `/clinics/${item.id}`);
          optometrists = optometrists.filter(
            (item) => path !== `/optometrists/${item.id}`,
          );
          services = services.filter((item) => path !== `/services/${item.id}`);
        }

        return respond(
          deleteStatus,
          deleteDetail === undefined ? {} : { detail: deleteDetail },
        );
      }

      if (path === "/clinics?active_only=false") return respond(200, clinics);
      if (path === "/optometrists") return respond(200, optometrists);
      if (path === "/optometrists/7/clinics") return respond(200, []);
      if (path === "/services?active_only=false") {
        return respond(200, services);
      }

      return respond(404, {});
    },
  );
});

afterEach(() => {
  access.current = ownerAccess;
});

function deleteCalls() {
  return mockAdminFetch.mock.calls.filter(
    ([, init]) => (init as RequestInit | undefined)?.method === "DELETE",
  );
}

describe("Deleting", () => {
  it("needs a second click, and Keep backs out", async () => {
    render(<AdminServicesPage />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Delete Contact Lens Fitting",
      }),
    );

    // nothing is sent on the first click
    expect(deleteCalls()).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Keep" }));

    expect(
      screen.getByRole("button", { name: "Delete Contact Lens Fitting" }),
    ).toBeInTheDocument();
    expect(deleteCalls()).toHaveLength(0);
  });

  it("deletes a service and takes it off the list", async () => {
    render(<AdminServicesPage />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Delete Contact Lens Fitting",
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Confirm delete" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      'Deleted "Contact Lens Fitting".',
    );
    expect(deleteCalls()[0][0]).toBe("/services/5");
    await waitFor(() => {
      expect(
        screen.queryByDisplayValue("Contact Lens Fitting"),
      ).not.toBeInTheDocument();
    });
  });

  it("shows the server's reason when upcoming bookings block it", async () => {
    deleteStatus = 409;
    deleteDetail =
      "Contact Lens Fitting has 2 upcoming appointments. Cancel them first, then delete.";

    render(<AdminServicesPage />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Delete Contact Lens Fitting",
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Confirm delete" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(deleteDetail);
    // still listed
    expect(
      screen.getByDisplayValue("Contact Lens Fitting"),
    ).toBeInTheDocument();
  });

  it("deletes a clinic as the owner", async () => {
    render(<AdminClinicsPage />);

    fireEvent.click(await screen.findByText("HavenView Optics"));
    fireEvent.click(
      screen.getByRole("button", { name: "Delete HavenView Optics" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Confirm delete" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      'Deleted "HavenView Optics".',
    );
    expect(deleteCalls()[0][0]).toBe("/clinics/1");
    // back to the empty editor, not a form for a clinic that is gone
    expect(screen.getByText("Select a clinic")).toBeInTheDocument();
  });

  it("offers staff no delete for a clinic", async () => {
    access.current = {
      ready: true,
      failed: false,
      isOwner: false,
      canManage: () => true,
    };

    render(<AdminClinicsPage />);

    fireEvent.click(await screen.findByText("HavenView Optics"));

    expect(
      screen.queryByRole("button", { name: "Delete HavenView Optics" }),
    ).not.toBeInTheDocument();
  });

  it("deletes an optometrist as the owner", async () => {
    render(<AdminOptometristsPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));
    fireEvent.click(
      await screen.findByRole("button", { name: "Delete Shahina Shaikh" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Confirm delete" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Deleted Shahina Shaikh.",
    );
    expect(deleteCalls()[0][0]).toBe("/optometrists/7");
  });

  it("offers staff no delete for an optometrist", async () => {
    access.current = {
      ready: true,
      failed: false,
      isOwner: false,
      canManage: () => true,
    };

    render(<AdminOptometristsPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    await screen.findByRole("heading", { name: "Clinics" });
    expect(
      screen.queryByRole("button", { name: "Delete Shahina Shaikh" }),
    ).not.toBeInTheDocument();
  });
});
