import { useCallback, useEffect, useState } from "react";

import { useAdminAuth } from "../auth/AdminAuthContext";
import { useAdminAccess } from "../auth/useAdminAccess";
import type { Clinic } from "../api/patient";
import { emailNote, readEmailStatus } from "../lib/emailStatus";
import { formatPhone } from "../lib/phone";
import "./AdminKnowledgePage.css";
import "./AdminBookingsPage.css";

const TORONTO = "America/Toronto";

type Entry = {
  id: number;
  start_at: string;
  end_at: string;
  status: "booked" | "cancelled";
  cancelled_at: string | null;
  appointment_price: string;
  patient: {
    id: number;
    first_name: string;
    last_name: string;
    phone: string | null;
    email: string | null;
  } | null;
  optometrist_id: number;
  optometrist_name: string;
  service_name: string;
  booked_by_staff: boolean;
};

type DaySheet = {
  clinic_id: number;
  clinic_name: string;
  date: string;
  appointments: Entry[];
};

// today's date in Toronto as YYYY-MM-DD
function torontoToday(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TORONTO }).format(
    new Date(),
  );
}

// moves a YYYY-MM-DD date by whole days without timezone drift
function shiftDate(value: string, days: number): string {
  const [year, month, day] = value.split("-").map(Number);
  const moved = new Date(Date.UTC(year, month - 1, day + days));

  return moved.toISOString().slice(0, 10);
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-CA", {
    hour: "numeric",
    minute: "2-digit",
    timeZone: TORONTO,
  });
}

function formatLongDate(value: string): string {
  const [year, month, day] = value.split("-").map(Number);

  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString("en-CA", {
    weekday: "long",
    year: "numeric",
    month: "long",
    day: "numeric",
    timeZone: "UTC",
  });
}

export default function AdminBookingsPage() {
  const { adminFetch } = useAdminAuth();
  const access = useAdminAccess();

  const [clinics, setClinics] = useState<Clinic[]>([]);
  const [clinicId, setClinicId] = useState("");
  const [date, setDate] = useState(torontoToday());
  const [showCancelled, setShowCancelled] = useState(true);
  const [sheet, setSheet] = useState<DaySheet | null>(null);
  // the appointment awaiting a second click before it is cancelled
  const [confirmingId, setConfirmingId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  // fixed when the page opens; an appointment that starts while it is
  // open still shows Cancel, and the server answers that with a clear 409
  const [now] = useState(() => Date.now());

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        const response = await adminFetch("/clinics?active_only=false");

        if (!response.ok) {
          throw new Error("Unable to load clinics.");
        }

        if (active) setClinics((await response.json()) as Clinic[]);
      } catch (cause) {
        if (active) {
          setError(cause instanceof Error ? cause.message : "Request failed.");
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void load();

    return () => {
      active = false;
    };
  }, [adminFetch]);

  const manageable = clinics.filter((clinic) => access.canManage(clinic.id));

  // the first clinic this admin manages, until they pick another
  const selectedClinicId =
    clinicId || (manageable[0] ? String(manageable[0].id) : "");

  // fetches only; callers decide whether the answer is still wanted
  const fetchSheet = useCallback(async (): Promise<DaySheet> => {
    const params = new URLSearchParams({
      clinic_id: selectedClinicId,
      date,
      include_cancelled: String(showCancelled),
    });
    const response = await adminFetch(`/admin/appointments?${params}`);

    if (!response.ok) {
      throw new Error(`Unable to load appointments (${response.status}).`);
    }

    return (await response.json()) as DaySheet;
  }, [adminFetch, selectedClinicId, date, showCancelled]);

  useEffect(() => {
    if (loading || !access.ready || !selectedClinicId) return;

    // a slow answer for an earlier day must not replace a newer one
    let active = true;

    async function load() {
      try {
        const data = await fetchSheet();

        if (active) setSheet(data);
      } catch (cause) {
        if (active) {
          setError(cause instanceof Error ? cause.message : "Request failed.");
        }
      }
    }

    void load();

    return () => {
      active = false;
    };
  }, [loading, access.ready, selectedClinicId, fetchSheet]);

  async function cancel(entry: Entry) {
    if (busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(
        `/admin/appointments/${entry.id}/cancel`,
        { method: "POST" },
      );

      if (response.status === 409) {
        throw new Error(
          "This appointment has already started or was already cancelled.",
        );
      }

      if (!response.ok) {
        throw new Error(`Unable to cancel (${response.status}).`);
      }

      const name = entry.patient
        ? `${entry.patient.first_name} ${entry.patient.last_name}`
        : "the patient";
      // tells the desk whether it still needs to call the patient
      const note = emailNote("cancellation", await readEmailStatus(response));

      setNotice(
        `Cancelled ${name}'s appointment at ${formatTime(entry.start_at)}.` +
          `${note ? ` ${note}` : ""}`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to cancel.");
    } finally {
      setConfirmingId(null);
      setBusy(false);
      // reload either way, so the list shows what actually happened
      try {
        setSheet(await fetchSheet());
      } catch {
        // the error from the cancel, if any, is already showing
      }
    }
  }

  const booked = sheet?.appointments.filter(
    (entry) => entry.status === "booked",
  );

  return (
    <main className="admin-page day-sheet">
      <header className="admin-header">
        <div>
          <span className="site-eyebrow">DAY SHEET</span>
          <h1>Appointments</h1>
          <p>
            One clinic's day, earliest first. Print it for the front sheet.
            Cancelling frees the time for anyone to book.
          </p>
        </div>
      </header>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="success" role="status">
          {notice}
        </p>
      )}

      {access.failed && (
        <p className="error" role="alert">
          Could not load your account details. Reload the page to try again.
        </p>
      )}

      {loading || !access.ready ? (
        <p role="status">Loading...</p>
      ) : manageable.length === 0 ? (
        <p>You do not manage any clinics.</p>
      ) : (
        <section className="admin-editor">
          <div className="day-sheet-controls">
            <label>
              Clinic
              <select
                value={selectedClinicId}
                disabled={busy}
                onChange={(event) => setClinicId(event.target.value)}
              >
                {manageable.map((clinic) => (
                  <option key={clinic.id} value={String(clinic.id)}>
                    {clinic.name}
                  </option>
                ))}
              </select>
            </label>

            <label>
              Date
              <input
                type="date"
                value={date}
                disabled={busy}
                onChange={(event) => {
                  if (event.target.value) setDate(event.target.value);
                }}
              />
            </label>

            <button
              type="button"
              disabled={busy}
              onClick={() => setDate((current) => shiftDate(current, -1))}
            >
              Previous day
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setDate(torontoToday())}
            >
              Today
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setDate((current) => shiftDate(current, 1))}
            >
              Next day
            </button>

            <label className="day-sheet-check">
              <input
                type="checkbox"
                checked={showCancelled}
                disabled={busy}
                onChange={(event) => setShowCancelled(event.target.checked)}
              />
              Show cancelled
            </label>

            <button type="button" onClick={() => window.print()}>
              Print
            </button>
          </div>

          {sheet && (
            <>
              <h2 className="day-sheet-print-title">
                {sheet.clinic_name} · {formatLongDate(sheet.date)}
              </h2>

              <p>
                {formatLongDate(sheet.date)} · {booked?.length ?? 0} booked
              </p>

              {sheet.appointments.length === 0 ? (
                <p>No appointments this day.</p>
              ) : (
                <table className="day-sheet-table">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Patient</th>
                      <th>Phone</th>
                      <th>Optometrist</th>
                      <th>Service</th>
                      <th>Booked</th>
                      <th className="day-sheet-actions" aria-label="Actions" />
                    </tr>
                  </thead>
                  <tbody>
                    {sheet.appointments.map((entry) => {
                      const name = entry.patient
                        ? `${entry.patient.first_name} ${entry.patient.last_name}`
                        : "Unknown patient";
                      const cancellable =
                        entry.status === "booked" &&
                        new Date(entry.start_at).getTime() > now;

                      return (
                        <tr
                          key={entry.id}
                          className={
                            entry.status === "cancelled" ? "is-cancelled" : ""
                          }
                        >
                          <td>{formatTime(entry.start_at)}</td>
                          <td>{name}</td>
                          <td>{formatPhone(entry.patient?.phone ?? null)}</td>
                          <td>{entry.optometrist_name}</td>
                          <td>{entry.service_name}</td>
                          <td>
                            {entry.booked_by_staff ? "Front desk" : "Online"}
                          </td>
                          <td className="day-sheet-actions">
                            {entry.status === "cancelled" ? (
                              "Cancelled"
                            ) : !cancellable ? null : confirmingId ===
                              entry.id ? (
                              <>
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => void cancel(entry)}
                                >
                                  Confirm cancel
                                </button>{" "}
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => setConfirmingId(null)}
                                >
                                  Keep
                                </button>
                              </>
                            ) : (
                              <button
                                type="button"
                                disabled={busy}
                                aria-label={`Cancel ${name} at ${formatTime(entry.start_at)}`}
                                onClick={() => setConfirmingId(entry.id)}
                              >
                                Cancel
                              </button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </>
          )}
        </section>
      )}
    </main>
  );
}