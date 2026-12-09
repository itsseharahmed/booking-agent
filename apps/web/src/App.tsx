import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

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
import OwnerOnlyRoute from "./auth/OwnerOnlyRoute";
import AdminLayout from "./components/AdminLayout";
import AdminLoginPage from "./pages/AdminLoginPage";
import AdminClinicsPage from "./pages/AdminClinicsPage";
import AcceptInvitePage from "./pages/AcceptInvitePage";
import AdminTeamPage from "./pages/AdminTeamPage";
import ForgotPasswordPage from "./pages/ForgotPasswordPage";
import ResetPasswordPage from "./pages/ResetPasswordPage";
import AdminKnowledgePage from "./pages/AdminKnowledgePage";
import AdminOptometristsPage from "./pages/AdminOptometristsPage";
import AdminPracticePage from "./pages/AdminPracticePage";
import AdminSchedulesPage from "./pages/AdminSchedulesPage";
import AdminServicesPage from "./pages/AdminServicesPage";

export default function App() {
  return (
    <AuthProvider>
      <AdminAuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route
              path="/forgot-password"
              element={
                <ForgotPasswordPage
                  eyebrow="PATIENT PORTAL"
                  requestPath="/auth/password-reset"
                  signInPath="/login"
                />
              }
            />
            <Route
              path="/reset-password"
              element={
                <ResetPasswordPage
                  eyebrow="PATIENT PORTAL"
                  confirmPath="/auth/password-reset/confirm"
                  signInPath="/login"
                  forgotPath="/forgot-password"
                />
              }
            />

            <Route path="/admin/login" element={<AdminLoginPage />} />
            <Route path="/admin/accept-invite" element={<AcceptInvitePage />} />
            <Route
              path="/admin/forgot-password"
              element={
                <ForgotPasswordPage
                  eyebrow="PRACTICE ADMINISTRATION"
                  requestPath="/admin/auth/password-reset"
                  signInPath="/admin/login"
                />
              }
            />
            <Route
              path="/admin/reset-password"
              element={
                <ResetPasswordPage
                  eyebrow="PRACTICE ADMINISTRATION"
                  confirmPath="/admin/auth/password-reset/confirm"
                  signInPath="/admin/login"
                  forgotPath="/admin/forgot-password"
                />
              }
            />

            <Route element={<AdminProtectedRoute />}>
              <Route element={<AdminLayout />}>
                <Route
                  path="/admin"
                  element={<Navigate to="/admin/locations" replace />}
                />
                <Route path="/admin/locations" element={<AdminClinicsPage />} />
                <Route
                  path="/admin/optometrists"
                  element={<AdminOptometristsPage />}
                />
                <Route
                  path="/admin/schedules"
                  element={<AdminSchedulesPage />}
                />
                <Route
                  path="/admin/knowledge"
                  element={<AdminKnowledgePage />}
                />

                {/* practice-wide pages: staff are sent to Clinics */}
                <Route element={<OwnerOnlyRoute />}>
                  <Route
                    path="/admin/practice"
                    element={<AdminPracticePage />}
                  />
                  <Route
                    path="/admin/services"
                    element={<AdminServicesPage />}
                  />
                  <Route path="/admin/team" element={<AdminTeamPage />} />
                </Route>
              </Route>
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