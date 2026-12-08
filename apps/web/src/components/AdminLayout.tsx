import { NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAdminAuth } from "../auth/AdminAuthContext";
import "../styles/layout.css";

const navigation = [
  { label: "Practice information", path: "/admin/practice" },
  { label: "Clinics", path: "/admin/locations" },
  { label: "Services", path: "/admin/services" },
  { label: "Optometrists", path: "/admin/optometrists" },
  { label: "Schedules", path: "/admin/schedules" },
  { label: "Clinic information", path: "/admin/knowledge" },
];

export default function AdminLayout() {
  const { logout } = useAdminAuth();
  const navigate = useNavigate();

  function handleLogout() {
    logout();
    navigate("/admin/login", { replace: true });
  }

  return (
    <div className="site-shell">
      <aside className="site-sidebar">
        <div className="site-brand">
          <div className="site-brand-mark" aria-hidden="true">
            O
          </div>

          <div>
            <strong>Optometry</strong>
            <span>Administration</span>
          </div>
        </div>

        <div className="site-navigation-heading">MANAGE</div>

        <nav className="site-navigation" aria-label="Admin navigation">
          {navigation.map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              className={({ isActive }) =>
                `site-nav-link${isActive ? " is-active" : ""}`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="site-sidebar-footer">
          <span>Changes here affect what patients are told.</span>
        </div>
      </aside>

      <div className="site-workspace">
        <header className="site-topbar">
          <span className="site-topbar-label">PRACTICE ADMINISTRATION</span>

          <button type="button" className="site-logout" onClick={handleLogout}>
            Sign out
          </button>
        </header>

        <div className="site-content">
          <Outlet />
        </div>
      </div>
    </div>
  );
}
