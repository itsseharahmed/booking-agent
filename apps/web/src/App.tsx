import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
} from "react-router-dom";

import { AuthProvider } from "./auth/AuthContext";
import ProtectedRoute from "./auth/ProtectedRoute";
import AppLayout from "./components/AppLayout";
import AppointmentsPage from "./pages/AppointmentsPage";
import AssistantPage from "./pages/AssistantPage";
import ClinicsPage from "./pages/ClinicsPage";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";
import { AdminAuthProvider } from "./auth/AdminAuthContext";
import AdminProtectedRoute from "./auth/AdminProtectedRoute";
import AdminLoginPage from "./pages/AdminLoginPage";
import AdminKnowledgePage from "./pages/AdminKnowledgePage";

export default function App() {
  return (
    <AuthProvider>
      <AdminAuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />

            <Route path="/admin/login" element={<AdminLoginPage />} />

            <Route element={<AdminProtectedRoute />}>
              <Route
                path="/admin/knowledge"
                element={<AdminKnowledgePage />}
              />
            </Route>

            <Route element={<ProtectedRoute />}>
              <Route element={<AppLayout />}>
                <Route index element={<DashboardPage />} />
                <Route path="assistant" element={<AssistantPage />} />
                <Route path="appointments" element={<AppointmentsPage />} />
                <Route path="clinics" element={<ClinicsPage />} />
              </Route>
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AdminAuthProvider>
    </AuthProvider>
  );
}