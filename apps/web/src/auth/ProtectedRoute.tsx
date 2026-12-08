import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "./AuthContext";

export default function ProtectedRoute() {
  const { token, initializing } = useAuth();
  const location = useLocation();

  // the refresh cookie is still being checked; redirecting now would
  // bounce a signed-in patient to the login page on every reload
  if (initializing) {
    return <p role="status">Restoring your session...</p>;
  }

  if (!token) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return <Outlet />;
}
