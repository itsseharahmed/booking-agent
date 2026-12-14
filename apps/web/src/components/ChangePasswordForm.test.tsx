import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import ChangePasswordForm from "./ChangePasswordForm";

function respond(status: number, body: unknown = {}) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response);
}

function fill(current: string, next: string, confirmation = next) {
  fireEvent.change(screen.getByLabelText("Current password"), {
    target: { value: current },
  });
  fireEvent.change(screen.getByLabelText("New password"), {
    target: { value: next },
  });
  fireEvent.change(screen.getByLabelText("Confirm new password"), {
    target: { value: confirmation },
  });
  fireEvent.click(screen.getByRole("button", { name: "Change password" }));
}

describe("Change password form", () => {
  it("sends both passwords and clears the fields on success", async () => {
    const submit = vi.fn(() => respond(204));

    render(<ChangePasswordForm submit={submit} />);
    fill("OldPassword123!", "BrandNewPassword456!");

    expect(await screen.findByRole("status")).toHaveTextContent(
      /signed out/i,
    );
    expect(submit).toHaveBeenCalledWith(
      "OldPassword123!",
      "BrandNewPassword456!",
    );
    expect(screen.getByLabelText("Current password")).toHaveValue("");
    expect(screen.getByLabelText("New password")).toHaveValue("");
  });

  it("refuses mismatched new passwords without calling the server", async () => {
    const submit = vi.fn();

    render(<ChangePasswordForm submit={submit} />);
    fill("OldPassword123!", "BrandNewPassword456!", "SomethingElse789!");

    expect(await screen.findByRole("alert")).toHaveTextContent(/do not match/i);
    expect(submit).not.toHaveBeenCalled();
  });

  it("refuses a short new password without calling the server", async () => {
    const submit = vi.fn();

    render(<ChangePasswordForm submit={submit} />);
    fill("OldPassword123!", "short");

    expect(await screen.findByRole("alert")).toHaveTextContent(/12 characters/);
    expect(submit).not.toHaveBeenCalled();
  });

  it("refuses a new password equal to the current one", async () => {
    const submit = vi.fn();

    render(<ChangePasswordForm submit={submit} />);
    fill("SamePassword123!", "SamePassword123!");

    expect(await screen.findByRole("alert")).toHaveTextContent(/different/i);
    expect(submit).not.toHaveBeenCalled();
  });

  it("shows the server's reason for a wrong current password", async () => {
    const submit = vi.fn(() =>
      respond(400, { detail: "Your current password is incorrect." }),
    );

    render(<ChangePasswordForm submit={submit} />);
    fill("WrongPassword123!", "BrandNewPassword456!");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your current password is incorrect.",
    );
    // the fields stay filled so a typo can be corrected
    expect(screen.getByLabelText("New password")).not.toHaveValue("");
  });

  it("explains the rate limit", async () => {
    render(<ChangePasswordForm submit={() => respond(429)} />);
    fill("WrongPassword123!", "BrandNewPassword456!");

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/too many attempts/i);
    });
  });

  it("keeps typed passwords out of the markup", () => {
    render(<ChangePasswordForm submit={vi.fn()} />);

    const input = screen.getByLabelText("New password");
    fireEvent.change(input, { target: { value: "BrandNewPassword456!" } });

    expect(input.outerHTML).not.toContain("BrandNewPassword456!");
  });
});