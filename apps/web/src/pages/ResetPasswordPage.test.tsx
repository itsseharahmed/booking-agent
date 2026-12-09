import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import ResetPasswordPage from "./ResetPasswordPage";

function renderAt(search: string) {
  return render(
    <MemoryRouter initialEntries={[`/reset-password${search}`]}>
      <Routes>
        <Route
          path="/reset-password"
          element={
            <ResetPasswordPage
              eyebrow="PATIENT PORTAL"
              confirmPath="/auth/password-reset/confirm"
              signInPath="/login"
              forgotPath="/forgot-password"
            />
          }
        />
        <Route path="/login" element={<p>Sign in page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

function fillPasswords(password: string, confirmation: string) {
  fireEvent.change(screen.getByLabelText("New password"), {
    target: { value: password },
  });
  fireEvent.change(screen.getByLabelText("Confirm new password"), {
    target: { value: confirmation },
  });
  fireEvent.click(screen.getByRole("button", { name: "Set new password" }));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Reset password page", () => {
  it("explains a link that arrived without a token", () => {
    renderAt("");

    expect(screen.getByText("This link is incomplete.")).toBeInTheDocument();
    expect(screen.queryByLabelText("New password")).not.toBeInTheDocument();
  });

  it("sends the token and the new password", async () => {
    const fetchMock = vi.fn(async () => ({ ok: true, status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    renderAt("?token=abc123");
    fillPasswords("BrandNewPassword456!", "BrandNewPassword456!");

    await waitFor(() => {
      expect(screen.getByText("Sign in page")).toBeInTheDocument();
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "/auth/password-reset/confirm",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          token: "abc123",
          password: "BrandNewPassword456!",
        }),
      }),
    );
  });

  it("refuses mismatched passwords without calling the server", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    renderAt("?token=abc123");
    fillPasswords("BrandNewPassword456!", "SomethingElse12345!");

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/do not match/i);
    });

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("refuses a short password without calling the server", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    renderAt("?token=abc123");
    fillPasswords("short", "short");

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/12 characters/i);
    });

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("offers a new link when the token is spent", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: false, status: 400 })),
    );

    renderAt("?token=abc123");
    fillPasswords("BrandNewPassword456!", "BrandNewPassword456!");

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/no longer valid/i);
    });
  });

  it("keeps the typed password out of the markup", () => {
    renderAt("?token=abc123");

    const input = screen.getByLabelText("New password");

    fireEvent.change(input, { target: { value: "BrandNewPassword456!" } });

    // a controlled input would mirror this into the value attribute
    expect(input.outerHTML).not.toContain("BrandNewPassword456!");
  });
});