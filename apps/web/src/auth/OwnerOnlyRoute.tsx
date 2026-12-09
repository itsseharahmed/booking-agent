import { Navigate, Outlet, useOutletContext } from "react-router-dom";

import { accessFrom, type AdminOutletContext } from "./useAdminAccess";

// keeps staff off practice-wide pages they reach by typing the address
export default function OwnerOnlyRoute() {
  const context = useOutletContext<AdminOutletContext | undefined>();
  const access = accessFrom(context);

  if (!access.ready) {
    return <p role="status">Checking your access...</p>;
  }

  if (!access.isOwner) {
    return <Navigate to="/admin/locations" replace />;
  }

  // the context has to be passed on, or pages below lose the profile
  return <Outlet context={context} />;
}