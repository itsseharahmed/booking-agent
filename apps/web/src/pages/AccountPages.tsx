import { useCallback } from "react";

import { useAuth } from "../auth/AuthContext";
import ChangePasswordForm from "../components/ChangePasswordForm";

export default function AccountPage() {
  const { authenticatedFetch } = useAuth();

  const submit = useCallback(
    (currentPassword: string, newPassword: string) =>
      authenticatedFetch("/auth/password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      }),
    [authenticatedFetch],
  );

  return (
    <div className="site-page">
      <div className="site-page-heading">
        <span className="site-eyebrow">YOUR ACCOUNT</span>
        <h1>Change your password.</h1>
        <p>
          You stay signed in here. Any other device signed in to your account
          is signed out.
        </p>
      </div>

      <ChangePasswordForm submit={submit} />
    </div>
  );
}