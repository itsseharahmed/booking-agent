import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import AcceptInvitePage from "./AcceptInvitePage";

function renderAt(search: string) {
  return render(
    <MemoryRouter initialEntries={[`/admin/accept-invite${search}`]}>
      <Routes>
        <Route path="/admin/accept-invite" element={<AcceptInvitePage />} />
        <Route path="/admin/login" element={<p>Admin sign in</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

function fillPasswords(password: string, confirmation: string) {
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: password },
  });
  fireEvent.change(screen.getByLabelText("Confirm password"), {
    target: { value: confirmation },
  });
  fireEvent.click(screen.getByRole("button", { name: "Create account" }));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Accept invitation page", () => {
  it("explains a link without a token", () => {
    renderAt("");

    expect(screen.getByText("This link is incomplete.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
  });

  it("creates the account and sends the admin to sign in", async () => {
    const fetchMock = vi.fn(async () => ({ ok: true, status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    renderAt("?token=invite-token-123");
    fillPasswords("InvitedPassword123!", "InvitedPassword123!");

    await waitFor(() => {
      expect(screen.getByText("Admin sign in")).toBeInTheDocument();
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "/admin/invites/accept",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          token: "invite-token-123",
          password: "InvitedPassword123!",
        }),
      }),
    );
  });

  it("refuses mismatched passwords without calling the server", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    renderAt("?token=invite-token-123");
    fillPasswords("InvitedPassword123!", "SomethingElse12345!");

    expect(await screen.findByRole("alert")).toHaveTextContent(/do not match/i);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("explains a spent or withdrawn link", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: false, status: 400 })),
    );

    renderAt("?token=invite-token-123");
    fillPasswords("InvitedPassword123!", "InvitedPassword123!");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /no longer valid/i,
    );
  });

  it("points an existing admin to sign in", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: false, status: 409 })),
    );

    renderAt("?token=invite-token-123");
    fillPasswords("InvitedPassword123!", "InvitedPassword123!");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /sign in instead/i,
    );
  });

  it("keeps the typed password out of the markup", () => {
    renderAt("?token=invite-token-123");

    const input = screen.getByLabelText("Password");

    fireEvent.change(input, { target: { value: "InvitedPassword123!" } });

    expect(input.outerHTML).not.toContain("InvitedPassword123!");
  });
});