import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AdminKnowledgePage from "./AdminKnowledgePage";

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
    if (path === "/clinics?active_only=false") {
      return {
        ok: true,
        json: async () => [
          {
            id: 1,
            name: "Test Clinic",
            city: "Toronto",
            province: "ON",
          },
        ],
      };
    }

    if (path === "/admin/clinics/1/knowledge") {
      return {
        ok: true,
        json: async () => ({
          insurance_info: "Sun Life accepted",
          parking_info: "Free parking",
          accessibility_info: null,
          appointment_policy: null,
          additional_info: null,
        }),
      };
    }

    return { ok: false, status: 404 };
  });
});

describe("Admin clinic knowledge", () => {
  it("loads clinic information", async () => {
    render(
      <MemoryRouter>
        <AdminKnowledgePage />
      </MemoryRouter>,
    );

    fireEvent.click(
      await screen.findByRole("button", { name: /test clinic/i }),
    );

    expect(
      await screen.findByDisplayValue("Sun Life accepted"),
    ).toBeInTheDocument();
  });

  it("saves edited information", async () => {
    render(
      <MemoryRouter>
        <AdminKnowledgePage />
      </MemoryRouter>,
    );

    fireEvent.click(
      await screen.findByRole("button", { name: /test clinic/i }),
    );

    const input = await screen.findByLabelText("Parking");

    fireEvent.change(input, {
      target: { value: "Underground parking available" },
    });

    mockAdminFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({}),
    });

    fireEvent.click(
      screen.getByRole("button", { name: "Save changes" }),
    );

    await waitFor(() => {
      expect(
        screen.getByText("Clinic information saved successfully."),
      ).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/admin/clinics/1/knowledge",
      expect.objectContaining({
        method: "PUT",
      }),
    );
  });
});