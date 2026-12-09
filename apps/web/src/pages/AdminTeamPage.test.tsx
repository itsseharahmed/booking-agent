import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AdminTeamPage from "./AdminTeamPage";

const mockAdminFetch = vi.fn();

vi.mock("../auth/AdminAuthContext", () => ({
  useAdminAuth: () => ({ adminFetch: mockAdminFetch }),
}));

const clinics = [
  { id: 1, name: "HavenView Optics", is_active: true },
  { id: 2, name: "Lawrence Optical", is_active: true },
];

const pending = [
  {
    id: 7,
    email: "front.desk@example.com",
    clinic_ids: [2],
    expires_at: "2026-12-16T15:00:00Z",
    created_at: "2026-12-09T15:00:00Z",
  },
];

function respond(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

let invites: typeof pending;

beforeEach(() => {
  vi.clearAllMocks();
  invites = [...pending];

  mockAdminFetch.mockImplementation(
    async (path: string, init?: RequestInit) => {
      if (path === "/clinics") return respond(200, clinics);

      if (path === "/admin/invites" && !init?.method) {
        return respond(200, invites);
      }

      if (path === "/admin/invites" && init?.method === "POST") {
        return respond(201, {
          id: 8,
          email: "new@example.com",
          clinic_ids: [1],
          expires_at: "2026-12-16T15:00:00Z",
          created_at: "2026-12-09T15:00:00Z",
          email_sent: true,
        });
      }

      if (path === "/admin/invites/7" && init?.method === "DELETE") {
        invites = [];
        return respond(204, null);
      }

      return respond(404, {});
    },
  );
});

describe("Admin team page", () => {
  it("lists pending invitations with clinic names", async () => {
    render(<AdminTeamPage />);

    expect(
      await screen.findByText("front.desk@example.com"),
    ).toBeInTheDocument();
    expect(screen.getByText(/Lawrence Optical · expires/)).toBeInTheDocument();
  });

  it("sends an invitation for the chosen clinics", async () => {
    render(<AdminTeamPage />);

    fireEvent.change(await screen.findByLabelText("Email address"), {
      target: { value: " new@example.com " },
    });
    fireEvent.click(screen.getByLabelText("HavenView Optics"));
    fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));

    expect(
      await screen.findByText("Invitation sent to new@example.com."),
    ).toBeInTheDocument();

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/admin/invites",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ email: "new@example.com", clinic_ids: [1] }),
      }),
    );
  });

  it("refuses to send without a clinic", async () => {
    render(<AdminTeamPage />);

    fireEvent.change(await screen.findByLabelText("Email address"), {
      target: { value: "new@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /at least one clinic/i,
    );
    expect(mockAdminFetch).not.toHaveBeenCalledWith(
      "/admin/invites",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("warns when the invitation email could not be sent", async () => {
    const original = mockAdminFetch.getMockImplementation();

    mockAdminFetch.mockImplementation(
      async (path: string, init?: RequestInit) => {
        if (path === "/admin/invites" && init?.method === "POST") {
          return respond(201, {
            id: 8,
            email: "new@example.com",
            clinic_ids: [1],
            expires_at: "2026-12-16T15:00:00Z",
            created_at: "2026-12-09T15:00:00Z",
            email_sent: false,
          });
        }

        return original?.(path, init);
      },
    );

    render(<AdminTeamPage />);

    fireEvent.change(await screen.findByLabelText("Email address"), {
      target: { value: "new@example.com" },
    });
    fireEvent.click(screen.getByLabelText("HavenView Optics"));
    fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));

    expect(
      await screen.findByText(/email could not be sent/i),
    ).toBeInTheDocument();
  });

  it("shows the server's reason when an admin already exists", async () => {
    const original = mockAdminFetch.getMockImplementation();

    mockAdminFetch.mockImplementation(
      async (path: string, init?: RequestInit) => {
        if (path === "/admin/invites" && init?.method === "POST") {
          return respond(409, {
            detail: "An administrator with this email already exists.",
          });
        }

        return original?.(path, init);
      },
    );

    render(<AdminTeamPage />);

    fireEvent.change(await screen.findByLabelText("Email address"), {
      target: { value: "taken@example.com" },
    });
    fireEvent.click(screen.getByLabelText("HavenView Optics"));
    fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "An administrator with this email already exists.",
    );
  });

  it("withdraws an invitation only after confirming", async () => {
    render(<AdminTeamPage />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Withdraw invitation for front.desk@example.com",
      }),
    );

    // nothing is sent until the second click
    expect(mockAdminFetch).not.toHaveBeenCalledWith(
      "/admin/invites/7",
      expect.anything(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Confirm withdraw" }));

    await waitFor(() => {
      expect(screen.getByText("No pending invitations.")).toBeInTheDocument();
    });
    expect(mockAdminFetch).toHaveBeenCalledWith("/admin/invites/7", {
      method: "DELETE",
    });
  });

  it("tells staff the page is owner-only", async () => {
    mockAdminFetch.mockImplementation(async (path: string) =>
      path === "/clinics" ? respond(200, clinics) : respond(403, {}),
    );

    render(<AdminTeamPage />);

    expect(
      await screen.findByText(/only the practice owner can invite/i),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Email address")).not.toBeInTheDocument();
  });
});