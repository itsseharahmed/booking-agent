import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AdminLayout from "./AdminLayout";

const mockAdminFetch = vi.fn();

vi.mock("../auth/AdminAuthContext", () => ({
  useAdminAuth: () => ({ adminFetch: mockAdminFetch, logout: vi.fn() }),
}));

function renderLayout() {
  return render(
    <MemoryRouter initialEntries={["/admin/locations"]}>
      <Routes>
        <Route element={<AdminLayout />}>
          <Route path="/admin/locations" element={<p>Clinics page</p>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

function profile(role: "owner" | "staff") {
  return {
    ok: true,
    status: 200,
    json: async () => ({
      id: 1,
      email: `${role}@example.com`,
      role,
      clinic_ids: role === "owner" ? [] : [1],
    }),
  };
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("Admin layout", () => {
  it("shows the owner every page, including Team", async () => {
    mockAdminFetch.mockResolvedValue(profile("owner"));

    renderLayout();

    expect(
      await screen.findByText("owner@example.com · Owner"),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Team" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Services" })).toBeInTheDocument();
  });

  it("hides practice-wide pages from staff", async () => {
    mockAdminFetch.mockResolvedValue(profile("staff"));

    renderLayout();

    expect(
      await screen.findByText("staff@example.com · Staff"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Team" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Services" }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Clinics" })).toBeInTheDocument();
  });

  it("keeps owner-only links hidden if the profile cannot load", async () => {
    mockAdminFetch.mockRejectedValue(new Error("offline"));
    // the failure is reported on purpose; captured here so the test output
    // stays clean and the warning is checked rather than just printed
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});

    renderLayout();

    expect(await screen.findByText("Clinics page")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Team" })).not.toBeInTheDocument();
    expect(warn).toHaveBeenCalledWith(
      "Could not load the admin profile",
      expect.any(Error),
    );

    warn.mockRestore();
  });
});