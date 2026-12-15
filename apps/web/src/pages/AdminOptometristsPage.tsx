import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAdminAuth } from "../auth/AdminAuthContext";
import { useAdminAccess } from "../auth/useAdminAccess";
import type { Clinic, Optometrist, OptometristClinic } from "../api/patient";
import DeleteButton from "../components/DeleteButton";
import { deleteRecord } from "../lib/deleteRecord";
import "./AdminKnowledgePage.css";

type Draft = {
  first_name: string;
  last_name: string;
  license_number: string;
};

const emptyDraft: Draft = {
  first_name: "",
  last_name: "",
  license_number: "",
};

export default function AdminOptometristsPage() {
  const { adminFetch } = useAdminAuth();
  const access = useAdminAccess();

  const [optometrists, setOptometrists] = useState<Optometrist[]>([]);
  const [clinics, setClinics] = useState<Clinic[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [assigned, setAssigned] = useState<number[]>([]);
  const [newOptometrist, setNewOptometrist] = useState<Draft>(emptyDraft);
  const [adding, setAdding] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadOptometrists = useCallback(async (): Promise<Optometrist[]> => {
    const response = await adminFetch("/optometrists");

    if (!response.ok) {
      throw new Error("Unable to load optometrists.");
    }

    const data = (await response.json()) as Optometrist[];

    setOptometrists(data);
    return data;
  }, [adminFetch]);

  const loadAssignments = useCallback(
    async (optometristId: number) => {
      const response = await adminFetch(
        `/optometrists/${optometristId}/clinics`,
      );

      if (!response.ok) {
        throw new Error("Unable to load clinic assignments.");
      }

      const data = (await response.json()) as OptometristClinic[];

      setAssigned(data.map((row) => row.clinic_id));
    },
    [adminFetch],
  );

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        const [, clinicResponse] = await Promise.all([
          loadOptometrists(),
          adminFetch("/clinics?active_only=false"),
        ]);

        if (!clinicResponse.ok) {
          throw new Error("Unable to load clinics.");
        }

        if (active) {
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
  }, [adminFetch, loadOptometrists]);

  async function choose(optometrist: Optometrist) {
    setSelected(optometrist.id);
    setDraft({
      first_name: optometrist.first_name,
      last_name: optometrist.last_name,
      license_number: optometrist.license_number ?? "",
    });
    setAssigned([]);
    setAdding(false);
    setError("");
    setNotice("");
    setBusy(true);

    try {
      await loadAssignments(optometrist.id);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Request failed.");
    } finally {
      setBusy(false);
    }
  }

  async function saveDetails(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (selected === null || busy) return;

    if (!draft.first_name.trim() || !draft.last_name.trim()) {
      setError("Both names are required.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(`/optometrists/${selected}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          first_name: draft.first_name.trim(),
          last_name: draft.last_name.trim(),
          license_number: draft.license_number.trim() || null,
        }),
      });

      if (!response.ok) {
        throw new Error(`Unable to save (${response.status}).`);
      }

      await loadOptometrists();
      setNotice("Optometrist saved.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save.");
    } finally {
      setBusy(false);
    }
  }

  async function setActive(optometrist: Optometrist, isActive: boolean) {
    if (busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(`/optometrists/${optometrist.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: isActive }),
      });

      if (!response.ok) {
        throw new Error(`Unable to update (${response.status}).`);
      }

      await loadOptometrists();
      setNotice(
        isActive
          ? "This optometrist is taking appointments."
          : "This optometrist is not taking appointments.",
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to update.");
    } finally {
      setBusy(false);
    }
  }

  async function toggleClinic(clinic: Clinic, assign: boolean) {
    if (selected === null || busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = assign
        ? await adminFetch(`/optometrists/${selected}/clinics`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ clinic_id: clinic.id }),
          })
        : await adminFetch(`/optometrists/${selected}/clinics/${clinic.id}`, {
            method: "DELETE",
          });

      if (!response.ok) {
        // 409 on removal means shifts still reference the assignment
        const detail =
          response.status === 409
            ? "Remove this clinic's shifts first."
            : `Unable to update the assignment (${response.status}).`;

        throw new Error(detail);
      }

      await loadAssignments(selected);
      setNotice(
        assign ? `Assigned to ${clinic.name}.` : `Removed from ${clinic.name}.`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to update.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(optometrist: Optometrist) {
    if (busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      await deleteRecord(adminFetch, `/optometrists/${optometrist.id}`);
      setSelected(null);
      await loadOptometrists();
      setNotice(`Deleted ${optometrist.first_name} ${optometrist.last_name}.`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to delete.");
    } finally {
      setBusy(false);
    }
  }

  async function addOptometrist(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (busy) return;

    if (!newOptometrist.first_name.trim() || !newOptometrist.last_name.trim()) {
      setError("Both names are required.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch("/optometrists", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          first_name: newOptometrist.first_name.trim(),
          last_name: newOptometrist.last_name.trim(),
          license_number: newOptometrist.license_number.trim() || null,
        }),
      });

      if (!response.ok) {
        throw new Error(`Unable to add (${response.status}).`);
      }

      const created = (await response.json()) as Optometrist;

      await loadOptometrists();
      setNewOptometrist(emptyDraft);
      await choose(created);
      setNotice(`Added ${created.first_name} ${created.last_name}.`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to add.");
    } finally {
      setBusy(false);
    }
  }

  const selectedOptometrist = optometrists.find(
    (optometrist) => optometrist.id === selected,
  );

  // staff change assignments only at their own clinics, but still see
  // where else a doctor works, since that explains clashing hours
  const listedClinics = clinics.filter(
    (clinic) => access.canManage(clinic.id) || assigned.includes(clinic.id),
  );

  return (
    <main className="admin-page">
      <header className="admin-header">
        <div>
          <span className="site-eyebrow">PRACTITIONERS</span>
          <h1>Optometrists</h1>
          <p>
            Who works where. A patient can only book with an optometrist who is
            assigned to a clinic and has shifts there, so set the assignment
            here and the hours under Schedules.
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
          Could not load your account details, so editing is turned off. Reload
          the page to try again.
        </p>
      )}

      {loading || !access.ready ? (
        <p role="status">Loading optometrists...</p>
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

            {access.isOwner && (
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setAdding(true);
                  setSelected(null);
                  setError("");
                  setNotice("");
                }}
              >
                <strong>Add an optometrist</strong>
              </button>
            )}
          </aside>

          <section className="admin-editor">
            {adding ? (
              <>
                <h2>Add an optometrist</h2>

                <form onSubmit={(event) => void addOptometrist(event)}>
                  <div className="admin-field">
                    <label htmlFor="new-first-name">First name</label>
                    <input
                      id="new-first-name"
                      type="text"
                      maxLength={100}
                      disabled={busy}
                      value={newOptometrist.first_name}
                      onChange={(event) =>
                        setNewOptometrist((current) => ({
                          ...current,
                          first_name: event.target.value,
                        }))
                      }
                    />

                    <label htmlFor="new-last-name">Last name</label>
                    <input
                      id="new-last-name"
                      type="text"
                      maxLength={100}
                      disabled={busy}
                      value={newOptometrist.last_name}
                      onChange={(event) =>
                        setNewOptometrist((current) => ({
                          ...current,
                          last_name: event.target.value,
                        }))
                      }
                    />

                    <label htmlFor="new-license">License number</label>
                    <input
                      id="new-license"
                      type="text"
                      maxLength={100}
                      disabled={busy}
                      value={newOptometrist.license_number}
                      onChange={(event) =>
                        setNewOptometrist((current) => ({
                          ...current,
                          license_number: event.target.value,
                        }))
                      }
                    />
                  </div>

                  <button className="admin-save" type="submit" disabled={busy}>
                    {busy ? "Working..." : "Add optometrist"}
                  </button>
                </form>
              </>
            ) : selected === null || !selectedOptometrist ? (
              <div className="admin-placeholder">
                <h2>Select an optometrist</h2>
                <p>
                  {access.isOwner
                    ? "Choose someone to edit their details and clinics."
                    : "Choose someone to manage which of your clinics they work at."}
                </p>
              </div>
            ) : (
              <>
                <h2>
                  {selectedOptometrist.first_name}{" "}
                  {selectedOptometrist.last_name}
                </h2>

                {access.isOwner ? (
                  <form onSubmit={(event) => void saveDetails(event)}>
                    <div className="admin-field">
                      <label htmlFor="first-name">First name</label>
                      <input
                        id="first-name"
                        type="text"
                        maxLength={100}
                        disabled={busy}
                        value={draft.first_name}
                        onChange={(event) =>
                          setDraft((current) => ({
                            ...current,
                            first_name: event.target.value,
                          }))
                        }
                      />

                      <label htmlFor="last-name">Last name</label>
                      <input
                        id="last-name"
                        type="text"
                        maxLength={100}
                        disabled={busy}
                        value={draft.last_name}
                        onChange={(event) =>
                          setDraft((current) => ({
                            ...current,
                            last_name: event.target.value,
                          }))
                        }
                      />

                      <label htmlFor="license">License number</label>
                      <input
                        id="license"
                        type="text"
                        maxLength={100}
                        disabled={busy}
                        value={draft.license_number}
                        onChange={(event) =>
                          setDraft((current) => ({
                            ...current,
                            license_number: event.target.value,
                          }))
                        }
                      />
                    </div>

                    <div className="admin-topic-actions">
                      <button type="submit" disabled={busy}>
                        Save details
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          void setActive(
                            selectedOptometrist,
                            !selectedOptometrist.is_active,
                          )
                        }
                      >
                        {selectedOptometrist.is_active
                          ? "Stop taking appointments"
                          : "Start taking appointments"}
                      </button>
                      <DeleteButton
                        name={`${selectedOptometrist.first_name} ${selectedOptometrist.last_name}`}
                        disabled={busy}
                        onConfirm={() => void remove(selectedOptometrist)}
                      />
                    </div>
                    <p>
                      An optometrist with upcoming appointments cannot be
                      deleted. Deleting removes their shifts and clinic
                      assignments; past appointments keep their name.
                    </p>
                  </form>
                ) : (
                  <p>
                    {selectedOptometrist.license_number
                      ? `License ${selectedOptometrist.license_number}. `
                      : ""}
                    {selectedOptometrist.is_active
                      ? "Taking appointments."
                      : "Not taking appointments."}{" "}
                    Names, licences and availability are managed by the practice
                    owner.
                  </p>
                )}

                <h2>Clinics</h2>
                <p>
                  An inactive clinic cannot be assigned. Removing a clinic is
                  refused while shifts there still exist.
                </p>

                {listedClinics.map((clinic) => {
                  const isAssigned = assigned.includes(clinic.id);
                  const action = isAssigned ? "Remove" : "Assign";

                  return (
                    <div className="admin-field" key={clinic.id}>
                      <span>
                        {clinic.name}
                        {clinic.is_active ? "" : " (closed)"}
                      </span>
                      {access.canManage(clinic.id) ? (
                        /* the name has to say which clinic: "Remove" alone
                           repeats once per clinic and reads as ambiguous */
                        <button
                          type="button"
                          aria-label={`${action} ${clinic.name}`}
                          disabled={busy || (!isAssigned && !clinic.is_active)}
                          onClick={() => void toggleClinic(clinic, !isAssigned)}
                        >
                          {action}
                        </button>
                      ) : (
                        <span> · assigned</span>
                      )}
                    </div>
                  );
                })}
              </>
            )}
          </section>
        </div>
      )}
    </main>
  );
}
