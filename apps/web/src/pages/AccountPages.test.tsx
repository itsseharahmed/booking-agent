import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AccountPage from "./AccountPages";
import AdminAccountPage from "./AdminAccountPage";

const mockAuthenticatedFetch = vi.fn();
const mockAdminFetch = vi.fn();

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({ authenticatedFetch: mockAuthenticatedFetch }),
}));

vi.mock("../auth/AdminAuthContext", () => ({
  useAdminAuth: () => ({ adminFetch: mockAdminFetch }),
}));

beforeEach(() => {
  vi.clearAllMocks();
  const ok = { ok: true, status: 204, json: async () => ({}) };
  mockAuthenticatedFetch.mockResolvedValue(ok);
  mockAdminFetch.mockResolvedValue(ok);
});

function change() {
  fireEvent.change(screen.getByLabelText("Current password"), {
    target: { value: "OldPassword123!" },
  });
  fireEvent.change(screen.getByLabelText("New password"), {
    target: { value: "BrandNewPassword456!" },
  });
  fireEvent.change(screen.getByLabelText("Confirm new password"), {
    target: { value: "BrandNewPassword456!" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Change password" }));
}

const body = JSON.stringify({
  current_password: "OldPassword123!",
  new_password: "BrandNewPassword456!",
});

describe("Account pages", () => {
  it("sends a patient's change to the patient endpoint", async () => {
    render(<AccountPage />);
    change();

    expect(await screen.findByRole("status")).toBeInTheDocument();
    expect(mockAuthenticatedFetch).toHaveBeenCalledWith(
      "/auth/password",
      expect.objectContaining({ method: "POST", body }),
    );
    expect(mockAdminFetch).not.toHaveBeenCalled();
  });

  it("sends an admin's change to the admin endpoint", async () => {
    render(<AdminAccountPage />);
    change();

    expect(await screen.findByRole("status")).toBeInTheDocument();
    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/admin/auth/password",
      expect.objectContaining({ method: "POST", body }),
    );
    expect(mockAuthenticatedFetch).not.toHaveBeenCalled();
  });
});