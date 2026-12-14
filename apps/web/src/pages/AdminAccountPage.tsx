import { useCallback } from "react";

import { useAdminAuth } from "../auth/AdminAuthContext";
import ChangePasswordForm from "../components/ChangePasswordForm";
import "./AdminKnowledgePage.css";

export default function AdminAccountPage() {
  const { adminFetch } = useAdminAuth();

  const submit = useCallback(
    (currentPassword: string, newPassword: string) =>
      adminFetch("/admin/auth/password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      }),
    [adminFetch],
  );

  return (
    <main className="admin-page">
      <header className="admin-header">
        <div>
          <span className="site-eyebrow">MY ACCOUNT</span>
          <h1>Change your password</h1>
          <p>
            You stay signed in here. Any other device signed in to this account
            is signed out.
          </p>
        </div>
      </header>

      <section className="admin-editor">
        <ChangePasswordForm submit={submit} />
      </section>
    </main>
  );
}