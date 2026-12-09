import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import AdminSchedulesPage from "./AdminSchedulesPage";
import type { AdminAccess } from "../auth/useAdminAccess";

const mockAdminFetch = vi.fn();
const mockLogout = vi.fn();

vi.mock("../auth/AdminAuthContext", () => ({
  useAdminAuth: () => ({
    adminFetch: mockAdminFetch,
    logout: mockLogout,
  }),
}));

// the page renders outside AdminLayout here, so the signed-in admin's
// permissions are supplied directly; tests default to the owner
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

beforeEach(() => {
  access.current = ownerAccess;
});

afterEach(() => {
  access.current = ownerAccess;
});

// a staff admin who manages only the given clinics
function staffAccess(clinicIds: number[]): AdminAccess {
  return {
    ready: true,
    failed: false,
    isOwner: false,
    canManage: (clinicId) => clinicIds.includes(clinicId),
  };
}

const shaikh = {
  id: 7,
  first_name: "Shahina",
  last_name: "Shaikh",
  license_number: null,
  is_active: true,
};

const unassigned = { ...shaikh, id: 8, first_name: "Jordan", last_name: "Lee" };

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

// thursday is 3 and sunday is 6, matching python's date.weekday()
const thursday = {
  id: 11,
  optometrist_id: 7,
  clinic_id: 1,
  day_of_week: 3,
  start_time: "17:30:00",
  end_time: "20:00:00",
  is_active: true,
};

const sunday = {
  id: 12,
  optometrist_id: 7,
  clinic_id: 1,
  day_of_week: 6,
  start_time: "11:00:00",
  end_time: "17:00:00",
  is_active: true,
};

beforeEach(() => {
  vi.clearAllMocks();

  mockAdminFetch.mockImplementation(async (path: string) => {
    if (path === "/optometrists") {
      return { ok: true, json: async () => [shaikh, unassigned] };
    }

    if (path === "/clinics?active_only=false") {
      return { ok: true, json: async () => [havenview] };
    }

    if (path === "/schedules?optometrist_id=7") {
      return { ok: true, json: async () => [thursday, sunday] };
    }

    if (path === "/optometrists/7/clinics") {
      return {
        ok: true,
        json: async () => [{ optometrist_id: 7, clinic_id: 1 }],
      };
    }

    if (path === "/schedules?optometrist_id=8") {
      return { ok: true, json: async () => [] };
    }

    if (path === "/optometrists/8/clinics") {
      return { ok: true, json: async () => [] };
    }

    return { ok: false, status: 404, json: async () => ({}) };
  });
});

describe("Admin schedules", () => {
  it("labels shifts with the right weekday", async () => {
    render(<AdminSchedulesPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    expect(
      await screen.findByText("Thursday at HavenView Optics"),
    ).toBeInTheDocument();
    expect(screen.getByText("Sunday at HavenView Optics")).toBeInTheDocument();
  });

  it("trims the seconds off the stored times", async () => {
    render(<AdminSchedulesPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    expect(await screen.findByLabelText(/Thursday at/)).toHaveValue("17:30");
    expect(screen.getByLabelText("Thursday end time")).toHaveValue("20:00");
  });

  it("sends the user to Optometrists when no clinic is assigned", async () => {
    render(<AdminSchedulesPage />);

    fireEvent.click(await screen.findByText("Jordan Lee"));

    expect(await screen.findByText("No clinics assigned")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Add shift" }),
    ).not.toBeInTheDocument();
  });

  it("adds a shift with the numeric weekday", async () => {
    render(<AdminSchedulesPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    fireEvent.change(await screen.findByLabelText("Clinic"), {
      target: { value: "1" },
    });
    fireEvent.change(screen.getByLabelText("Day"), {
      target: { value: "3" },
    });
    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "17:30" },
    });
    fireEvent.change(screen.getByLabelText("End time"), {
      target: { value: "20:00" },
    });

    mockAdminFetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    fireEvent.click(screen.getByRole("button", { name: "Add shift" }));

    await waitFor(() => {
      expect(screen.getByText("Shift added.")).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/schedules",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          optometrist_id: 7,
          clinic_id: 1,
          day_of_week: 3,
          start_time: "17:30",
          end_time: "20:00",
        }),
      }),
    );
  });

  it("rejects an end time that is not after the start", async () => {
    render(<AdminSchedulesPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    fireEvent.change(await screen.findByLabelText("Clinic"), {
      target: { value: "1" },
    });
    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "20:00" },
    });
    fireEvent.change(screen.getByLabelText("End time"), {
      target: { value: "17:30" },
    });

    mockAdminFetch.mockClear();

    fireEvent.click(screen.getByRole("button", { name: "Add shift" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        /end time must be later/i,
      );
    });

    expect(mockAdminFetch).not.toHaveBeenCalled();
  });

  it("explains a clash rather than showing a 409", async () => {
    render(<AdminSchedulesPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    fireEvent.change(await screen.findByLabelText("Clinic"), {
      target: { value: "1" },
    });
    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "09:00" },
    });
    fireEvent.change(screen.getByLabelText("End time"), {
      target: { value: "12:00" },
    });

    mockAdminFetch.mockResolvedValueOnce({ ok: false, status: 409 });

    fireEvent.click(screen.getByRole("button", { name: "Add shift" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        /already an active shift at that clinic on that day/i,
      );
    });
  });

  it("pauses a shift without deleting it", async () => {
    render(<AdminSchedulesPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    const pause = (await screen.findAllByRole("button", { name: "Pause" }))[0];

    mockAdminFetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    fireEvent.click(pause);

    await waitFor(() => {
      expect(screen.getByText("Shift paused.")).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/schedules/11",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ is_active: false }),
      }),
    );
  });

  it("removes a shift", async () => {
    render(<AdminSchedulesPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    const remove = (
      await screen.findAllByRole("button", {
        name: "Remove",
      })
    )[0];

    mockAdminFetch.mockResolvedValueOnce({ ok: true, status: 204 });

    fireEvent.click(remove);

    await waitFor(() => {
      expect(screen.getByText("Shift removed.")).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/schedules/11",
      expect.objectContaining({ method: "DELETE" }),
    );
  });

  it("saves an edited start time on blur", async () => {
    render(<AdminSchedulesPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    const start = await screen.findByLabelText(/Thursday at/);

    fireEvent.change(start, { target: { value: "18:00" } });

    mockAdminFetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    fireEvent.blur(start);

    await waitFor(() => {
      expect(screen.getByText("Start time updated.")).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/schedules/11",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ start_time: "18:00" }),
      }),
    );
  });
});

describe("Admin schedules as staff", () => {
  it("shows other clinics' shifts without controls", async () => {
    // the doctor works only at HavenView, which this staff does not manage
    access.current = staffAccess([2]);

    render(<AdminSchedulesPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    expect(
      await screen.findByText(/Thursday at HavenView Optics/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pause" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
    expect(
      screen.getByText(/not assigned to any clinic you manage/i),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Clinic")).not.toBeInTheDocument();
  });

  it("keeps full controls at a clinic they manage", async () => {
    access.current = staffAccess([1]);

    render(<AdminSchedulesPage />);

    fireEvent.click(await screen.findByText("Shahina Shaikh"));

    expect(
      await screen.findAllByRole("button", { name: "Pause" }),
    ).toHaveLength(2);
    expect(screen.getByLabelText("Clinic")).toBeInTheDocument();
  });
});