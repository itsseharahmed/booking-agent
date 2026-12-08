import { Navigate, Outlet } from "react-router-dom";
import { useAdminAuth } from "./AdminAuthContext";

export default function AdminProtectedRoute() {
  const { token, initializing } = useAdminAuth();

  // the refresh cookie is still being checked; redirecting now would
  // bounce a signed-in admin to the login page on every reload
  if (initializing) {
    return <p role="status">Restoring your session...</p>;
  }

  return token ? <Outlet /> : <Navigate to="/admin/login" replace />;
}
