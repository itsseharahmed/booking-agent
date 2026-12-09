import { useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import "./LoginPage.css";

type Props = {
  eyebrow: string;
  confirmPath: string;
  signInPath: string;
  forgotPath: string;
};

const MINIMUM_LENGTH = 12;

export default function ResetPasswordPage({
  eyebrow,
  confirmPath,
  signInPath,
  forgotPath,
}: Props) {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  // uncontrolled: React mirrors a controlled value into the DOM
  // value attribute, which puts the typed password in the page markup
  const passwordRef = useRef<HTMLInputElement>(null);
  const confirmRef = useRef<HTMLInputElement>(null);

  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const token = searchParams.get("token") ?? "";

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const password = passwordRef.current?.value ?? "";
    const confirmation = confirmRef.current?.value ?? "";

    if (password.length < MINIMUM_LENGTH) {
      setError(`Password must contain at least ${MINIMUM_LENGTH} characters.`);
      return;
    }

    if (password !== confirmation) {
      setError("The two passwords do not match.");
      return;
    }

    setError("");
    setLoading(true);

    try {
      const response = await fetch(confirmPath, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, password }),
      });

      if (response.status === 400) {
        // the server gives one answer for unknown, expired and spent
        // links, so there is nothing more specific to say here
        setError(
          "This link is no longer valid. Request a new one and try again.",
        );
        return;
      }

      if (response.status === 422) {
        setError("That password was not accepted. Please choose another.");
        return;
      }

      if (!response.ok) {
        setError("Something went wrong. Please try again shortly.");
        return;
      }

      navigate(signInPath, {
        replace: true,
        state: { notice: "Your password has been changed. Please sign in." },
      });
    } catch {
      setError("Could not reach the server. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-page">
      <div className="auth-shell">
        <Link to={signInPath} className="auth-brand">
          <span className="auth-brand-mark">O</span>
          <span>Optometry</span>
        </Link>

        <div className="auth-card">
          <span className="site-eyebrow">{eyebrow}</span>

          {token ? (
            <>
              <h1>Choose a new password.</h1>
              <p className="auth-description">
                Setting a new password signs you out on every device.
              </p>

              <form onSubmit={(event) => void handleSubmit(event)}>
                <label htmlFor="reset-password">New password</label>
                <input
                  id="reset-password"
                  type="password"
                  autoComplete="new-password"
                  minLength={MINIMUM_LENGTH}
                  maxLength={128}
                  required
                  ref={passwordRef}
                />

                <label htmlFor="reset-confirm">Confirm new password</label>
                <input
                  id="reset-confirm"
                  type="password"
                  autoComplete="new-password"
                  minLength={MINIMUM_LENGTH}
                  maxLength={128}
                  required
                  ref={confirmRef}
                />

                {error && (
                  <p className="auth-error" role="alert">
                    {error}
                  </p>
                )}

                <button type="submit" disabled={loading}>
                  {loading ? "Saving..." : "Set new password"}
                </button>
              </form>

              <p className="auth-switch">
                <Link to={forgotPath}>Request a new link</Link>
              </p>
            </>
          ) : (
            <>
              <h1>This link is incomplete.</h1>
              {/* reaching the page without a token usually means an email
                  client truncated the link */}
              <p className="auth-description">
                The reset link is missing its token. Open the link from your
                email again, or request a new one.
              </p>
              <p className="auth-switch">
                <Link to={forgotPath}>Request a new link</Link>
              </p>
            </>
          )}
        </div>
      </div>
    </main>
  );
}