import { useOutletContext } from "react-router-dom";

import type { AdminProfile } from "./adminProfile";

// what AdminLayout hands to every admin page through its Outlet
export type AdminOutletContext = {
  profile: AdminProfile | null;
  // true when /admin/me could not be loaded
  failed: boolean;
};

export type AdminAccess = {
  // false until the profile has loaded or failed
  ready: boolean;
  failed: boolean;
  isOwner: boolean;
  canManage: (clinicId: number) => boolean;
};

// turns the layout's context into the questions pages actually ask
export function accessFrom(
  context: AdminOutletContext | null | undefined,
): AdminAccess {
  const profile = context?.profile ?? null;
  const failed = context?.failed ?? false;
  const isOwner = profile?.role === "owner";

  return {
    ready: profile !== null || failed,
    failed,
    isOwner,
    // with no profile nothing is manageable: the safe answer while
    // loading, and the right one if loading failed
    canManage: (clinicId) =>
      isOwner || (profile?.clinic_ids.includes(clinicId) ?? false),
  };
}

// the signed-in admin's permissions, for showing only usable controls.
// The server enforces the same rules; this only hides what would fail.
export function useAdminAccess(): AdminAccess {
  return accessFrom(useOutletContext<AdminOutletContext | undefined>());
}