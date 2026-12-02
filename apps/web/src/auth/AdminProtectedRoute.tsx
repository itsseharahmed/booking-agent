import { Navigate, Outlet } from "react-router-dom";
import { useAdminAuth } from "./AdminAuthContext";

export default function AdminProtectedRoute() {
  const { token } = useAdminAuth();

  return token ? (
    <Outlet />
  ) : (
    <Navigate to="/admin/login" replace />
  );
}