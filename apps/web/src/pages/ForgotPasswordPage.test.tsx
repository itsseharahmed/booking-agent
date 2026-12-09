import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import ForgotPasswordPage from "./ForgotPasswordPage";

function renderPage() {
  return render(
    <MemoryRouter>
      <ForgotPasswordPage
        eyebrow="PATIENT PORTAL"
        requestPath="/auth/password-reset"
        signInPath="/login"
      />
    </MemoryRouter>,
  );
}

async function submit(email: string) {
  fireEvent.change(screen.getByLabelText("Email address"), {
    target: { value: email },
  });

  fireEvent.click(screen.getByRole("button", { name: "Send reset link" }));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Forgot password page", () => {
  it("asks the server for a link", async () => {
    const fetchMock = vi.fn(async () => ({ ok: true, status: 202 }));
    vi.stubGlobal("fetch", fetchMock);

    renderPage();
    await submit("  patient@example.com  ");

    await waitFor(() => {
      expect(screen.getByText("Check your email.")).toBeInTheDocument();
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "/auth/password-reset",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ email: "patient@example.com" }),
      }),
    );
  });

  it("says the same thing for an address with no account", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: true, status: 202 })),
    );

    renderPage();
    await submit("nobody@example.com");

    await waitFor(() => {
      expect(screen.getByText("Check your email.")).toBeInTheDocument();
    });

    // naming a missing account here would undo the server's refusal to
    // confirm which addresses are registered
    expect(
      screen.getByText(/if that address has an account/i),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("reports a rate limit as something to wait out", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: false, status: 429 })),
    );

    renderPage();
    await submit("patient@example.com");

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/too many requests/i);
    });

    expect(screen.queryByText("Check your email.")).not.toBeInTheDocument();
  });

  it("reports an unreachable server", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new Error("offline");
      }),
    );

    renderPage();
    await submit("patient@example.com");

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/could not reach/i);
    });
  });
});