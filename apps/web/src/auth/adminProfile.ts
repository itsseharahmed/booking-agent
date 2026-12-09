// the signed-in administrator, as returned by GET /admin/me

export type AdminRole = "owner" | "staff";

export type AdminProfile = {
  id: number;
  email: string;
  role: AdminRole;
  // empty for the owner, who manages every clinic
  clinic_ids: number[];
};

// validates the server's answer instead of trusting its shape
export function parseAdminProfile(data: unknown): AdminProfile {
  if (typeof data !== "object" || data === null) {
    throw new Error("Invalid profile response.");
  }

  const record = data as Record<string, unknown>;

  if (
    typeof record.id !== "number" ||
    typeof record.email !== "string" ||
    (record.role !== "owner" && record.role !== "staff") ||
    !Array.isArray(record.clinic_ids) ||
    !record.clinic_ids.every((value) => typeof value === "number")
  ) {
    throw new Error("Invalid profile response.");
  }

  return {
    id: record.id,
    email: record.email,
    role: record.role,
    clinic_ids: record.clinic_ids as number[],
  };
}