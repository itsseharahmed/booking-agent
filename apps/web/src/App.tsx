import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { AuthProvider } from "./auth/AuthContext";
import ProtectedRoute from "./auth/ProtectedRoute";
import AppLayout from "./components/AppLayout";
import AppointmentsPage from "./pages/AppointmentsPage";
import AssistantPage from "./pages/AssistantPage";
import BookPage from "./pages/BookPage";
import ClinicsPage from "./pages/ClinicsPage";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";
import { AdminAuthProvider } from "./auth/AdminAuthContext";
import AdminProtectedRoute from "./auth/AdminProtectedRoute";
import OwnerOnlyRoute from "./auth/OwnerOnlyRoute";
import ForgotPasswordPage from "./pages/ForgotPasswordPage";
import ResetPasswordPage from "./pages/ResetPasswordPage";
import AccountPage from "./pages/AccountPages";

// admin pages load on first visit, so patients never download them; this
// also keeps the main bundle under Vite's 500 kB warning
const AdminLayout = lazy(() => import("./components/AdminLayout"));
const AdminLoginPage = lazy(() => import("./pages/AdminLoginPage"));
const AdminClinicsPage = lazy(() => import("./pages/AdminClinicsPage"));
const AdminFrontDeskPage = lazy(() => import("./pages/AdminFrontDeskPage"));
const AdminBookingsPage = lazy(() => import("./pages/AdminBookingsPage"));
const AcceptInvitePage = lazy(() => import("./pages/AcceptInvitePage"));
const AdminTeamPage = lazy(() => import("./pages/AdminTeamPage"));
const AdminActivityPage = lazy(() => import("./pages/AdminActivityPage"));
const AdminAccountPage = lazy(() => import("./pages/AdminAccountPage"));
const AdminKnowledgePage = lazy(() => import("./pages/AdminKnowledgePage"));
const AdminOptometristsPage = lazy(
  () => import("./pages/AdminOptometristsPage"),
);
const AdminPracticePage = lazy(() => import("./pages/AdminPracticePage"));
const AdminSchedulesPage = lazy(() => import("./pages/AdminSchedulesPage"));
const AdminServicesPage = lazy(() => import("./pages/AdminServicesPage"));

export default function App() {
  return (
    <AuthProvider>
      <AdminAuthProvider>
        <BrowserRouter>
          <Suspense fallback={<p role="status">Loading...</p>}>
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
              <Route
                path="/admin/accept-invite"
                element={<AcceptInvitePage />}
              />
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
                  <Route
                    path="/admin/front-desk"
                    element={<AdminFrontDeskPage />}
                  />
                  {/* not /admin/appointments: the dev proxy sends that to the API */}
                  <Route
                    path="/admin/bookings"
                    element={<AdminBookingsPage />}
                  />
                  <Route path="/admin/account" element={<AdminAccountPage />} />
                  <Route
                    path="/admin/locations"
                    element={<AdminClinicsPage />}
                  />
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
                    {/* not /admin/audit: the dev proxy sends that to the API */}
                    <Route
                      path="/admin/activity"
                      element={<AdminActivityPage />}
                    />
                  </Route>
                </Route>
              </Route>

              <Route element={<ProtectedRoute />}>
                <Route element={<AppLayout />}>
                  <Route index element={<DashboardPage />} />
                  <Route path="book" element={<BookPage />} />
                  <Route path="assistant" element={<AssistantPage />} />
                  <Route path="appointments" element={<AppointmentsPage />} />
                  <Route path="clinics" element={<ClinicsPage />} />
                  <Route path="account" element={<AccountPage />} />
                </Route>
              </Route>

              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </AdminAuthProvider>
    </AuthProvider>
  );
}