import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAdminAuth } from "../auth/AdminAuthContext";
import { useAdminAccess } from "../auth/useAdminAccess";
import type {
  Clinic,
  Optometrist,
  OptometristClinic,
  WorkingSchedule,
} from "../api/patient";
import { WEEKDAYS, toTimeInput } from "../lib/weekdays";
import "./AdminKnowledgePage.css";

type ShiftDraft = {
  clinic_id: string;
  day_of_week: string;
  start_time: string;
  end_time: string;
};

const emptyShift: ShiftDraft = {
  clinic_id: "",
  day_of_week: "0",
  start_time: "",
  end_time: "",
};

export default function AdminSchedulesPage() {
  const { adminFetch } = useAdminAuth();
  const access = useAdminAccess();

  const [optometrists, setOptometrists] = useState<Optometrist[]>([]);
  const [clinics, setClinics] = useState<Clinic[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [assigned, setAssigned] = useState<number[]>([]);
  const [shifts, setShifts] = useState<WorkingSchedule[]>([]);
  const [newShift, setNewShift] = useState<ShiftDraft>(emptyShift);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        const [optometristResponse, clinicResponse] = await Promise.all([
          adminFetch("/optometrists"),
          adminFetch("/clinics?active_only=false"),
        ]);

        if (!optometristResponse.ok || !clinicResponse.ok) {
          throw new Error("Unable to load optometrists and clinics.");
        }

        if (active) {
          setOptometrists((await optometristResponse.json()) as Optometrist[]);
          setClinics((await clinicResponse.json()) as Clinic[]);
        }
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

  const loadShifts = useCallback(
    async (optometristId: number) => {
      const [shiftResponse, assignmentResponse] = await Promise.all([
        adminFetch(`/schedules?optometrist_id=${optometristId}`),
        adminFetch(`/optometrists/${optometristId}/clinics`),
      ]);

      if (!shiftResponse.ok || !assignmentResponse.ok) {
        throw new Error("Unable to load the shifts for this optometrist.");
      }

      setShifts((await shiftResponse.json()) as WorkingSchedule[]);
      setAssigned(
        ((await assignmentResponse.json()) as OptometristClinic[]).map(
          (row) => row.clinic_id,
        ),
      );
    },
    [adminFetch],
  );

  async function choose(optometrist: Optometrist) {
    setSelected(optometrist.id);
    setShifts([]);
    setAssigned([]);
    setNewShift(emptyShift);
    setError("");
    setNotice("");
    setBusy(true);

    try {
      await loadShifts(optometrist.id);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Request failed.");
    } finally {
      setBusy(false);
    }
  }

  // the api reports a clash with the one-active-shift-per-day rule as 409
  function describeFailure(status: number, action: string): string {
    if (status === 409) {
      return "There is already an active shift at that clinic on that day.";
    }

    if (status === 422) {
      return "Check the clinic assignment and that the end time is later than the start.";
    }

    return `Unable to ${action} the shift (${status}).`;
  }

  async function addShift(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (selected === null || busy) return;

    if (!newShift.clinic_id) {
      setError("Choose a clinic.");
      return;
    }

    if (!newShift.start_time || !newShift.end_time) {
      setError("Enter both a start and an end time.");
      return;
    }

    if (newShift.start_time >= newShift.end_time) {
      setError("The end time must be later than the start time.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch("/schedules", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          optometrist_id: selected,
          clinic_id: Number(newShift.clinic_id),
          day_of_week: Number(newShift.day_of_week),
          start_time: newShift.start_time,
          end_time: newShift.end_time,
        }),
      });

      if (!response.ok) {
        throw new Error(describeFailure(response.status, "add"));
      }

      await loadShifts(selected);
      setNewShift({ ...emptyShift, day_of_week: newShift.day_of_week });
      setNotice("Shift added.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to add.");
    } finally {
      setBusy(false);
    }
  }

  async function patchShift(
    shift: WorkingSchedule,
    changes: Record<string, unknown>,
    message: string,
  ) {
    if (selected === null || busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(`/schedules/${shift.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(changes),
      });

      if (!response.ok) {
        throw new Error(describeFailure(response.status, "update"));
      }

      await loadShifts(selected);
      setNotice(message);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to update.");
    } finally {
      setBusy(false);
    }
  }

  async function deleteShift(shift: WorkingSchedule) {
    if (selected === null || busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(`/schedules/${shift.id}`, {
        method: "DELETE",
      });

      if (!response.ok) {
        throw new Error(`Unable to remove the shift (${response.status}).`);
      }

      await loadShifts(selected);
      setNotice("Shift removed.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to remove.");
    } finally {
      setBusy(false);
    }
  }

  function clinicName(clinicId: number): string {
    return (
      clinics.find((clinic) => clinic.id === clinicId)?.name ??
      `Clinic ${clinicId}`
    );
  }

  const assignedClinics = clinics.filter((clinic) =>
    assigned.includes(clinic.id),
  );

  // shifts can only be added where this admin manages the clinic
  const addableClinics = assignedClinics.filter((clinic) =>
    access.canManage(clinic.id),
  );

  return (
    <main className="admin-page">
      <header className="admin-header">
        <div>
          <span className="site-eyebrow">WEEKLY HOURS</span>
          <h1>Schedules</h1>
          <p>
            Recurring weekly shifts. Appointment slots are generated from these,
            so a day with no active shift has nothing to book. One active shift
            per clinic per day.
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
          Could not load your account details, so editing is turned off.
          Reload the page to try again.
        </p>
      )}

      {loading || !access.ready ? (
        <p role="status">Loading schedules...</p>
      ) : (
        <div className="admin-columns">
          <aside className="admin-clinic-list">
            <h2>Optometrists</h2>

            {optometrists.length === 0 && <p>No optometrists yet.</p>}

            {optometrists.map((optometrist) => (
              <button
                key={optometrist.id}
                type="button"
                className={selected === optometrist.id ? "selected" : ""}
                disabled={busy}
                onClick={() => void choose(optometrist)}
              >
                <strong>
                  {optometrist.first_name} {optometrist.last_name}
                </strong>
                <span>
                  {optometrist.is_active
                    ? "Taking appointments"
                    : "Not taking appointments"}
                </span>
              </button>
            ))}
          </aside>

          <section className="admin-editor">
            {selected === null ? (
              <div className="admin-placeholder">
                <h2>Select an optometrist</h2>
                <p>Choose someone to see and edit their weekly hours.</p>
              </div>
            ) : assignedClinics.length === 0 ? (
              <div className="admin-placeholder">
                <h2>No clinics assigned</h2>
                <p>
                  Assign this optometrist to a clinic under Optometrists before
                  adding shifts.
                </p>
              </div>
            ) : (
              <>
                <h2>Shifts</h2>

                {shifts.length === 0 && <p>No shifts yet.</p>}

                {shifts.map((shift) =>
                  access.canManage(shift.clinic_id) ? (
                    <div className="admin-field" key={shift.id}>
                      <label htmlFor={`shift-${shift.id}-start`}>
                        {WEEKDAYS[shift.day_of_week]} at{" "}
                        {clinicName(shift.clinic_id)}
                        {shift.is_active ? "" : " (inactive)"}
                      </label>

                      <input
                        id={`shift-${shift.id}-start`}
                        type="time"
                        disabled={busy}
                        defaultValue={toTimeInput(shift.start_time)}
                        onBlur={(event) => {
                          const value = event.target.value;

                          if (value && value !== toTimeInput(shift.start_time)) {
                            void patchShift(
                              shift,
                              { start_time: value },
                              "Start time updated.",
                            );
                          }
                        }}
                      />

                      <input
                        aria-label={`${WEEKDAYS[shift.day_of_week]} end time`}
                        type="time"
                        disabled={busy}
                        defaultValue={toTimeInput(shift.end_time)}
                        onBlur={(event) => {
                          const value = event.target.value;

                          if (value && value !== toTimeInput(shift.end_time)) {
                            void patchShift(
                              shift,
                              { end_time: value },
                              "End time updated.",
                            );
                          }
                        }}
                      />

                      <div className="admin-topic-actions">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            void patchShift(
                              shift,
                              { is_active: !shift.is_active },
                              shift.is_active
                                ? "Shift paused."
                                : "Shift resumed.",
                            )
                          }
                        >
                          {shift.is_active ? "Pause" : "Resume"}
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void deleteShift(shift)}
                        >
                          Remove
                        </button>
                      </div>
                    </div>
                  ) : (
                    // a shift at a clinic this admin does not manage is
                    // shown for context, since it is why a new one can clash
                    <div className="admin-field" key={shift.id}>
                      <p>
                        {WEEKDAYS[shift.day_of_week]} at{" "}
                        {clinicName(shift.clinic_id)}
                        {shift.is_active ? "" : " (inactive)"}:{" "}
                        {toTimeInput(shift.start_time)}–
                        {toTimeInput(shift.end_time)}
                      </p>
                    </div>
                  ),
                )}

                {addableClinics.length === 0 ? (
                  <p>
                    This optometrist is not assigned to any clinic you manage,
                    so you cannot add shifts for them.
                  </p>
                ) : (
                  <>
                    <h2>Add a shift</h2>

                    <form onSubmit={(event) => void addShift(event)}>
                      <div className="admin-field">
                        <label htmlFor="shift-clinic">Clinic</label>
                        <select
                          id="shift-clinic"
                          disabled={busy}
                          value={newShift.clinic_id}
                          onChange={(event) =>
                            setNewShift((current) => ({
                              ...current,
                              clinic_id: event.target.value,
                            }))
                          }
                        >
                          <option value="">Choose a clinic</option>
                          {addableClinics.map((clinic) => (
                            <option key={clinic.id} value={String(clinic.id)}>
                              {clinic.name}
                            </option>
                          ))}
                        </select>

                        <label htmlFor="shift-day">Day</label>
                        <select
                          id="shift-day"
                          disabled={busy}
                          value={newShift.day_of_week}
                          onChange={(event) =>
                            setNewShift((current) => ({
                              ...current,
                              day_of_week: event.target.value,
                            }))
                          }
                        >
                          {WEEKDAYS.map((label, index) => (
                            <option key={label} value={String(index)}>
                              {label}
                            </option>
                          ))}
                        </select>

                        <label htmlFor="shift-start">Start time</label>
                        <input
                          id="shift-start"
                          type="time"
                          disabled={busy}
                          value={newShift.start_time}
                          onChange={(event) =>
                            setNewShift((current) => ({
                              ...current,
                              start_time: event.target.value,
                            }))
                          }
                        />

                        <label htmlFor="shift-end">End time</label>
                        <input
                          id="shift-end"
                          type="time"
                          disabled={busy}
                          value={newShift.end_time}
                          onChange={(event) =>
                            setNewShift((current) => ({
                              ...current,
                              end_time: event.target.value,
                            }))
                          }
                        />
                      </div>

                      <button className="admin-save" type="submit" disabled={busy}>
                        {busy ? "Working..." : "Add shift"}
                      </button>
                    </form>
                  </>
                )}
              </>
            )}
          </section>
        </div>
      )}
    </main>
  );
}