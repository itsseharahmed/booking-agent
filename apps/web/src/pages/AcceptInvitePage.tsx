import { useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import "./LoginPage.css";

const MINIMUM_LENGTH = 12;

export default function AcceptInvitePage() {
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
      const response = await fetch("/admin/invites/accept", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, password }),
      });

      if (response.status === 400) {
        // one answer for unknown, expired, withdrawn and used links
        setError(
          "This invitation is no longer valid. Ask the practice owner to send a new one.",
        );
        return;
      }

      if (response.status === 409) {
        setError(
          "An administrator account already exists for this email. Sign in instead.",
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

      navigate("/admin/login", {
        replace: true,
        state: { notice: "Your account is ready. Please sign in." },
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
        <Link to="/admin/login" className="auth-brand">
          <span className="auth-brand-mark">O</span>
          <span>Optometry</span>
        </Link>

        <div className="auth-card">
          <span className="site-eyebrow">PRACTICE ADMINISTRATION</span>

          {token ? (
            <>
              <h1>Accept your invitation.</h1>
              <p className="auth-description">
                Choose a password for your administrator account.
              </p>

              <form onSubmit={(event) => void handleSubmit(event)}>
                <label htmlFor="invite-password">Password</label>
                <input
                  id="invite-password"
                  type="password"
                  autoComplete="new-password"
                  minLength={MINIMUM_LENGTH}
                  maxLength={128}
                  required
                  ref={passwordRef}
                />

                <label htmlFor="invite-confirm">Confirm password</label>
                <input
                  id="invite-confirm"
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
                  {loading ? "Creating account..." : "Create account"}
                </button>
              </form>
            </>
          ) : (
            <>
              <h1>This link is incomplete.</h1>
              {/* usually an email client cut the link short */}
              <p className="auth-description">
                The invitation link is missing its token. Open the link from
                your email again.
              </p>
              <p className="auth-switch">
                <Link to="/admin/login">Go to sign in</Link>
              </p>
            </>
          )}
        </div>
      </div>
    </main>
  );
}