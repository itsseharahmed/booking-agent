import { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAdminAuth } from "../auth/AdminAuthContext";
import { parseAdminProfile, type AdminProfile } from "../auth/adminProfile";
import type { AdminOutletContext } from "../auth/useAdminAccess";
import "../styles/layout.css";
import "../styles/admin-forms.css";

type NavigationItem = {
  label: string;
  path: string;
  // practice-wide pages: staff would only meet 403s there
  ownerOnly?: boolean;
};

const navigation: NavigationItem[] = [
  // first, because booking callers is what the front desk does most
  { label: "Front desk", path: "/admin/front-desk" },
  { label: "Appointments", path: "/admin/bookings" },
  { label: "Practice information", path: "/admin/practice", ownerOnly: true },
  { label: "Clinics", path: "/admin/locations" },
  { label: "Services", path: "/admin/services", ownerOnly: true },
  { label: "Optometrists", path: "/admin/optometrists" },
  { label: "Schedules", path: "/admin/schedules" },
  { label: "Clinic information", path: "/admin/knowledge" },
  { label: "Team", path: "/admin/team", ownerOnly: true },
  { label: "Activity", path: "/admin/activity", ownerOnly: true },
  // every admin, staff included, manages their own password
  { label: "My account", path: "/admin/account" },
];

export default function AdminLayout() {
  const { adminFetch, logout } = useAdminAuth();
  const navigate = useNavigate();

  // null until loaded; owner-only links stay hidden until the server
  // confirms the role, so staff never see them flash into view
  const [profile, setProfile] = useState<AdminProfile | null>(null);
  // pages stop waiting and turn editing off when the profile fails
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        const response = await adminFetch("/admin/me");

        if (!response.ok) {
          throw new Error(`status ${response.status}`);
        }

        const loaded = parseAdminProfile(await response.json());

        if (active) setProfile(loaded);
      } catch (cause) {
        // owner-only links stay hidden and editing is turned off; the
        // server enforces access regardless, but say why in the console
        console.warn("Could not load the admin profile", cause);

        if (active) setFailed(true);
      }
    }

    void load();

    return () => {
      active = false;
    };
  }, [adminFetch]);

  function handleLogout() {
    logout();
    navigate("/admin/login", { replace: true });
  }

  const isOwner = profile?.role === "owner";
  const visible = navigation.filter((item) => !item.ownerOnly || isOwner);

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
          {visible.map((item) => (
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
          <span className="site-topbar-label">
            {profile
              ? `${profile.email} · ${isOwner ? "Owner" : "Staff"}`
              : "PRACTICE ADMINISTRATION"}
          </span>

          <button type="button" className="site-logout" onClick={handleLogout}>
            Sign out
          </button>
        </header>

        <div className="site-content">
          {/* pages read this through useAdminAccess */}
          <Outlet context={{ profile, failed } satisfies AdminOutletContext} />
        </div>
      </div>
    </div>
  );
}