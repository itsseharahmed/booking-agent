import { useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAdminAuth } from "../auth/AdminAuthContext";
import "./LoginPage.css";

export default function AdminLoginPage() {
  const { token, login } = useAdminAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState("");
  // uncontrolled: React mirrors a controlled value into the DOM
  // value attribute, which puts the typed password in the page markup
  const passwordRef = useRef<HTMLInputElement>(null);
  // set by the reset page after a successful password change
  const notice =
    typeof location.state?.notice === "string" ? location.state.notice : "";

  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  if (token) {
    return <Navigate to="/admin/knowledge" replace />;
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");

    try {
      await login(email.trim(), passwordRef.current?.value ?? "");
      navigate("/admin/knowledge", { replace: true });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to sign in.");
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

        <section className="auth-card">
          <span className="site-eyebrow">ADMINISTRATION</span>
          <h1>Admin sign in.</h1>

          <p className="auth-description">
            Manage clinic information and appointment policies.
          </p>

          <form onSubmit={(event) => void submit(event)}>
            <label htmlFor="admin-email">Email address</label>
            <input
              id="admin-email"
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />

            <label htmlFor="admin-password">Password</label>
            <input
              id="admin-password"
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
            <Link to="/admin/forgot-password">Forgot your password?</Link>
          </p>
        </section>
      </div>
    </main>
  );
}