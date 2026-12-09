import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import "./LoginPage.css";

type Props = {
  eyebrow: string;
  requestPath: string;
  signInPath: string;
};

export default function ForgotPasswordPage({
  eyebrow,
  requestPath,
  signInPath,
}: Props) {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setLoading(true);

    try {
      const response = await fetch(requestPath, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim() }),
      });

      if (response.status === 429) {
        setError("Too many requests. Please wait a few minutes and try again.");
        return;
      }

      if (!response.ok) {
        setError("Something went wrong. Please try again shortly.");
        return;
      }

      setSent(true);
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

          {sent ? (
            <>
              <h1>Check your email.</h1>
              {/* the same words whether or not an account exists: saying
                  "no account found" would undo the server's refusal to
                  confirm which addresses are registered */}
              <p className="auth-description">
                If that address has an account, a reset link is on its way. The
                link works once and expires in 30 minutes.
              </p>
              <p className="auth-switch">
                <Link to={signInPath}>Back to sign in</Link>
              </p>
            </>
          ) : (
            <>
              <h1>Forgot your password?</h1>
              <p className="auth-description">
                Enter your email address and we will send you a link to choose a
                new one.
              </p>

              <form onSubmit={(event) => void handleSubmit(event)}>
                <label htmlFor="forgot-email">Email address</label>
                <input
                  id="forgot-email"
                  type="email"
                  autoComplete="username"
                  required
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="you@example.com"
                />

                {error && (
                  <p className="auth-error" role="alert">
                    {error}
                  </p>
                )}

                <button type="submit" disabled={loading}>
                  {loading ? "Sending..." : "Send reset link"}
                </button>
              </form>

              <p className="auth-switch">
                Remembered it? <Link to={signInPath}>Sign in</Link>
              </p>
            </>
          )}
        </div>
      </div>
    </main>
  );
}