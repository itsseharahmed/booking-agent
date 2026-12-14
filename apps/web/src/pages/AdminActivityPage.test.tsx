import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AdminActivityPage from "./AdminActivityPage";

const mockAdminFetch = vi.fn();

vi.mock("../auth/AdminAuthContext", () => ({
  useAdminAuth: () => ({ adminFetch: mockAdminFetch }),
}));

function respond(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

const clinics = [
  { id: 1, name: "HavenView Optics" },
  { id: 2, name: "Lawrence Optical" },
];

const booked = {
  id: 12,
  // 3:05 PM UTC is 10:05 AM in Toronto in December
  occurred_at: "2026-12-14T15:05:00Z",
  actor_type: "patient",
  actor_label: "Amina Khan",
  action: "appointment.booked",
  summary:
    "Booked Amina Khan with Shahina Shaikh (Eye exam) at HavenView Optics",
  details: { channel: "assistant" },
};

const closed = {
  id: 11,
  occurred_at: "2026-12-14T14:00:00Z",
  actor_type: "admin",
  actor_label: "owner@example.com",
  action: "clinic.closed",
  summary: "Closed clinic Lawrence Optical",
  details: { is_active: false },
};

const older = {
  ...closed,
  id: 4,
  summary: "Added clinic Lawrence Optical",
  action: "clinic.created",
};

let auditCalls: string[];

beforeEach(() => {
  vi.clearAllMocks();
  auditCalls = [];

  mockAdminFetch.mockImplementation(async (path: string) => {
    if (path === "/clinics") return respond(200, clinics);

    if (path.startsWith("/admin/audit")) {
      auditCalls.push(path);

      if (path.includes("before_id=11")) {
        return respond(200, { events: [older], next_before_id: null });
      }

      return respond(200, { events: [booked, closed], next_before_id: 11 });
    }

    return respond(404, {});
  });
});

describe("Admin activity page", () => {
  it("lists events newest first with who did them and how", async () => {
    render(<AdminActivityPage />);

    expect(await screen.findByText(booked.summary)).toBeInTheDocument();
    expect(
      screen.getByText("By Amina Khan (patient), through the assistant"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("By owner@example.com (admin)"),
    ).toBeInTheDocument();
    // shown in Toronto time
    expect(screen.getByText(/10:05/)).toBeInTheDocument();
    expect(auditCalls[0]).toBe("/admin/audit");
  });

  it("loads older events below the ones already shown", async () => {
    render(<AdminActivityPage />);
    await screen.findByText(booked.summary);

    fireEvent.click(screen.getByRole("button", { name: "Load older" }));

    expect(await screen.findByText(older.summary)).toBeInTheDocument();
    expect(screen.getByText(booked.summary)).toBeInTheDocument();
    expect(auditCalls[1]).toBe("/admin/audit?before_id=11");
    // the last page has no button
    expect(
      screen.queryByRole("button", { name: "Load older" }),
    ).not.toBeInTheDocument();
  });

  it("asks the server again when a filter changes", async () => {
    render(<AdminActivityPage />);
    await screen.findByText(booked.summary);
    await screen.findByRole("option", { name: "Lawrence Optical" });

    fireEvent.change(screen.getByLabelText("Clinic"), {
      target: { value: "2" },
    });
    fireEvent.change(screen.getByLabelText("Show"), {
      target: { value: "clinic" },
    });

    await waitFor(() => {
      expect(auditCalls).toContain("/admin/audit?clinic_id=2&category=clinic");
    });
  });

  it("tells staff the log is the owner's", async () => {
    mockAdminFetch.mockImplementation(async (path: string) =>
      path === "/clinics" ? respond(200, clinics) : respond(403, {}),
    );

    render(<AdminActivityPage />);

    expect(
      await screen.findByText(
        "Only the practice owner can see the activity log.",
      ),
    ).toBeInTheDocument();
  });

  it("says so when the log cannot be loaded", async () => {
    mockAdminFetch.mockImplementation(async (path: string) =>
      path === "/clinics" ? respond(200, clinics) : respond(500, {}),
    );

    render(<AdminActivityPage />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Unable to load activity (500).",
    );
  });
});