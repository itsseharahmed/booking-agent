import { useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import "./LoginPage.css";

export default function LoginPage() {
  const { token, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState("");
  // uncontrolled: React mirrors a controlled value into the DOM
  // value attribute, which puts the typed password in the page markup
  const passwordRef = useRef<HTMLInputElement>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  // set by the reset page after a successful password change
  const notice =
    typeof location.state?.notice === "string" ? location.state.notice : "";

  const from =
    typeof location.state?.from === "string" &&
    location.state.from.startsWith("/") &&
    !location.state.from.startsWith("//")
      ? location.state.from
      : "/";

  if (token) {
    return <Navigate to={from} replace />;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setLoading(true);

    try {
      await login(email.trim(), passwordRef.current?.value ?? "");
      navigate(from, { replace: true });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Login failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-page">
      <div className="auth-shell">
        <Link to="/login" className="auth-brand">
          <span className="auth-brand-mark">O</span>
          <span>Optometry</span>
        </Link>

        <div className="auth-card">
          <span className="site-eyebrow">PATIENT PORTAL</span>
          <h1>Welcome back.</h1>
          <p className="auth-description">
            Sign in to manage your appointments and eye care.
          </p>

          <form onSubmit={(event) => void handleSubmit(event)}>
            <label htmlFor="login-email">Email address</label>
            <input
              id="login-email"
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="you@example.com"
            />

            <label htmlFor="login-password">Password</label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              required
              ref={passwordRef}
            />

            {notice && (
              <p className="auth-notice" role="status">
                {notice}
              </p>
            )}

            {error && (
              <p className="auth-error" role="alert">
                {error}
              </p>
            )}

            <button type="submit" disabled={loading}>
              {loading ? "Signing in..." : "Sign in"}
            </button>
          </form>
          <p className="auth-switch">
            <Link to="/forgot-password">Forgot your password?</Link>
          </p>
          <p className="auth-switch">
            New here? <Link to="/register">Create an account</Link>
          </p>
        </div>

        <p className="auth-footer">Your appointments, all in one place.</p>
      </div>
    </main>
  );
}