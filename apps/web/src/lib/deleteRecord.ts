type AdminFetch = (path: string, init?: RequestInit) => Promise<Response>;

// deletes one record, or throws with the server's reason (for example
// "Shahina Shaikh has 2 upcoming appointments. Cancel them first, then
// delete.") so the page can show it as it is
export async function deleteRecord(
  adminFetch: AdminFetch,
  path: string,
): Promise<void> {
  const response = await adminFetch(path, { method: "DELETE" });

  if (response.ok) return;

  let detail: string | null = null;

  try {
    const data = (await response.json()) as { detail?: unknown };

    if (typeof data.detail === "string") detail = data.detail;
  } catch {
    // not JSON; the fallback below says enough
  }

  throw new Error(detail ?? `Unable to delete (${response.status}).`);
}
