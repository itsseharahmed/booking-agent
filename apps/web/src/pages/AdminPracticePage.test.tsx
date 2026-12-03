import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AdminPracticePage from "./AdminPracticePage";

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
    if (path === "/admin/practice-knowledge") {
      return {
        ok: true,
        json: async () => [
          {
            topic: "ohip_by_age",
            title: "OHIP coverage by age",
            content: "OHIP covers patients 19 and under and 65 and older.",
          },
        ],
      };
    }

    return { ok: false, status: 404, json: async () => ({}) };
  });
});

describe("Admin practice information", () => {
  it("loads the stored topics", async () => {
    render(<AdminPracticePage />);

    expect(
      await screen.findByDisplayValue("OHIP coverage by age"),
    ).toBeInTheDocument();

    expect(
      screen.getByDisplayValue(
        "OHIP covers patients 19 and under and 65 and older.",
      ),
    ).toBeInTheDocument();
  });

  it("saves an edited topic to its own endpoint", async () => {
    render(<AdminPracticePage />);

    const content = await screen.findByLabelText("ohip_by_age content");

    fireEvent.change(content, {
      target: { value: "Updated coverage wording." },
    });

    // the write itself, then the reload that follows it
    mockAdminFetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(
        screen.getByText(/saved "OHIP coverage by age"/i),
      ).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/admin/practice-knowledge/ohip_by_age",
      expect.objectContaining({
        method: "PUT",
        body: JSON.stringify({
          title: "OHIP coverage by age",
          content: "Updated coverage wording.",
        }),
      }),
    );
  });

  it("rejects an invalid identifier before calling the server", async () => {
    render(<AdminPracticePage />);

    fireEvent.change(await screen.findByLabelText("Identifier"), {
      target: { value: "Has Spaces" },
    });
    fireEvent.change(screen.getByLabelText("Title"), {
      target: { value: "Title" },
    });
    fireEvent.change(screen.getByLabelText("Content"), {
      target: { value: "Content." },
    });

    mockAdminFetch.mockClear();

    fireEvent.click(screen.getByRole("button", { name: "Add topic" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });

    expect(mockAdminFetch).not.toHaveBeenCalled();
  });

  it("removes a topic", async () => {
    render(<AdminPracticePage />);

    await screen.findByDisplayValue("OHIP coverage by age");

    mockAdminFetch.mockResolvedValueOnce({ ok: true, status: 204 });

    fireEvent.click(screen.getByRole("button", { name: "Remove" }));

    await waitFor(() => {
      expect(screen.getByText("Topic removed.")).toBeInTheDocument();
    });

    expect(mockAdminFetch).toHaveBeenCalledWith(
      "/admin/practice-knowledge/ohip_by_age",
      expect.objectContaining({ method: "DELETE" }),
    );
  });

  it("reports a failed load", async () => {
    mockAdminFetch.mockImplementation(async () => ({
      ok: false,
      status: 500,
      json: async () => ({}),
    }));

    render(<AdminPracticePage />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /unable to load practice information/i,
    );
  });
});
