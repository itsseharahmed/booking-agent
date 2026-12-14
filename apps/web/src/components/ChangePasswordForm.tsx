import { useRef, useState, type FormEvent } from "react";

import "./ChangePasswordForm.css";

const MINIMUM_LENGTH = 12;

type Props = {
  // posts the two passwords; patient and admin pages pass their own fetch
  submit: (currentPassword: string, newPassword: string) => Promise<Response>;
};

// reads FastAPI's error detail when it is a plain message
async function errorDetail(response: Response): Promise<string | null> {
  try {
    const data = (await response.json()) as { detail?: unknown };

    return typeof data.detail === "string" ? data.detail : null;
  } catch {
    return null;
  }
}

export default function ChangePasswordForm({ submit }: Props) {
  // uncontrolled: React mirrors a controlled value into the DOM value
  // attribute, which would put every typed password in the page markup
  const currentRef = useRef<HTMLInputElement>(null);
  const newRef = useRef<HTMLInputElement>(null);
  const confirmRef = useRef<HTMLInputElement>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  function clearFields() {
    for (const ref of [currentRef, newRef, confirmRef]) {
      if (ref.current) ref.current.value = "";
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (busy) return;

    const current = currentRef.current?.value ?? "";
    const next = newRef.current?.value ?? "";
    const confirmation = confirmRef.current?.value ?? "";

    setError("");
    setNotice("");

    if (!current) {
      setError("Enter your current password.");
      return;
    }

    if (next.length < MINIMUM_LENGTH) {
      setError(`Your new password must contain at least ${MINIMUM_LENGTH} characters.`);
      return;
    }

    if (next !== confirmation) {
      setError("The two new passwords do not match.");
      return;
    }

    if (next === current) {
      setError("Choose a password different from your current one.");
      return;
    }

    setBusy(true);

    try {
      const response = await submit(current, next);

      if (response.status === 429) {
        setError("Too many attempts. Wait a minute and try again.");
        return;
      }

      if (response.status === 401) {
        setError("Your session has expired. Sign in again to change your password.");
        return;
      }

      if (!response.ok) {
        setError(
          (await errorDetail(response)) ??
            `Unable to change your password (${response.status}).`,
        );
        return;
      }

      clearFields();
      setNotice(
        "Password changed. Any other devices signed in to this account have been signed out.",
      );
    } catch {
      setError("Could not reach the server. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="password-form" onSubmit={(event) => void handleSubmit(event)}>
      <label htmlFor="current-password">Current password</label>
      <input
        id="current-password"
        type="password"
        autoComplete="current-password"
        maxLength={128}
        required
        disabled={busy}
        ref={currentRef}
      />

      <label htmlFor="new-password">New password</label>
      <input
        id="new-password"
        type="password"
        autoComplete="new-password"
        minLength={MINIMUM_LENGTH}
        maxLength={128}
        required
        disabled={busy}
        ref={newRef}
      />

      <label htmlFor="confirm-password">Confirm new password</label>
      <input
        id="confirm-password"
        type="password"
        autoComplete="new-password"
        minLength={MINIMUM_LENGTH}
        maxLength={128}
        required
        disabled={busy}
        ref={confirmRef}
      />

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="success" role="status">
          {notice}
        </p>
      )}

      <button className="admin-save" type="submit" disabled={busy}>
        {busy ? "Saving..." : "Change password"}
      </button>
    </form>
  );
}