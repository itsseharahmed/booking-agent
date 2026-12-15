import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAdminAuth } from "../auth/AdminAuthContext";
import { useAdminAccess } from "../auth/useAdminAccess";
import type { Clinic } from "../api/patient";
import DeleteButton from "../components/DeleteButton";
import { deleteRecord } from "../lib/deleteRecord";
import "./AdminKnowledgePage.css";

type Details = {
  name: string;
  address_line1: string;
  address_line2: string;
  city: string;
  province: string;
  postal_code: string;
  country: string;
  phone: string;
};

const emptyDetails: Details = {
  name: "",
  address_line1: "",
  address_line2: "",
  city: "",
  province: "",
  postal_code: "",
  country: "CA",
  phone: "",
};

const detailFields: {
  key: keyof Details;
  label: string;
  maxLength: number;
  optional?: boolean;
}[] = [
  { key: "name", label: "Clinic name", maxLength: 150 },
  { key: "address_line1", label: "Address line 1", maxLength: 200 },
  {
    key: "address_line2",
    label: "Address line 2",
    maxLength: 200,
    optional: true,
  },
  { key: "city", label: "City", maxLength: 100 },
  { key: "province", label: "Province", maxLength: 100 },
  { key: "postal_code", label: "Postal code", maxLength: 20 },
  { key: "country", label: "Country code", maxLength: 2 },
  { key: "phone", label: "Phone", maxLength: 30, optional: true },
];

// turns a clinic record into the editable form values
function toDetails(clinic: Clinic): Details {
  return {
    name: clinic.name,
    address_line1: clinic.address_line1,
    address_line2: clinic.address_line2 ?? "",
    city: clinic.city,
    province: clinic.province,
    postal_code: clinic.postal_code,
    country: clinic.country,
    phone: clinic.phone ?? "",
  };
}

// the api rejects nulls on every field except these two
function toPayload(details: Details): Record<string, string | null> {
  return {
    name: details.name.trim(),
    address_line1: details.address_line1.trim(),
    address_line2: details.address_line2.trim() || null,
    city: details.city.trim(),
    province: details.province.trim(),
    postal_code: details.postal_code.trim(),
    country: details.country.trim().toUpperCase(),
    phone: details.phone.trim() || null,
  };
}

// names the first required field left blank
function firstMissingField(details: Details): string | null {
  for (const field of detailFields) {
    if (!field.optional && !details[field.key].trim()) {
      return field.label;
    }
  }

  return null;
}

export default function AdminClinicsPage() {
  const { adminFetch } = useAdminAuth();
  const access = useAdminAccess();

  const [clinics, setClinics] = useState<Clinic[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [details, setDetails] = useState<Details>(emptyDetails);
  const [price, setPrice] = useState("");
  const [newClinic, setNewClinic] = useState<Details>(emptyDetails);
  const [newPrice, setNewPrice] = useState("");
  const [adding, setAdding] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadClinics = useCallback(async (): Promise<Clinic[]> => {
    const response = await adminFetch("/clinics?active_only=false");

    if (!response.ok) {
      throw new Error("Unable to load clinics.");
    }

    const data = (await response.json()) as Clinic[];

    setClinics(data);
    return data;
  }, [adminFetch]);

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        await loadClinics();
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
  }, [loadClinics]);

  function choose(clinic: Clinic) {
    setSelected(clinic.id);
    setDetails(toDetails(clinic));
    setPrice(clinic.appointment_price);
    setAdding(false);
    setError("");
    setNotice("");
  }

  // keeps the selected clinic's form in step with a reloaded list
  function reselect(records: Clinic[], clinicId: number) {
    const found = records.find((clinic) => clinic.id === clinicId);

    if (found) {
      setDetails(toDetails(found));
      setPrice(found.appointment_price);
    }
  }

  async function saveDetails(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (selected === null || busy) return;

    const missing = firstMissingField(details);

    if (missing) {
      setError(`${missing} is required.`);
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(`/clinics/${selected}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(toPayload(details)),
      });

      if (!response.ok) {
        throw new Error(`Unable to save clinic (${response.status}).`);
      }

      reselect(await loadClinics(), selected);
      setNotice("Clinic details saved.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save.");
    } finally {
      setBusy(false);
    }
  }

  async function savePrice() {
    if (selected === null || busy) return;

    if (!/^\d+(\.\d{1,2})?$/.test(price.trim())) {
      setError("Enter the price as a number, for example 120 or 120.00.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(
        `/clinics/${selected}/appointment-price`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ appointment_price: price.trim() }),
        },
      );

      if (!response.ok) {
        throw new Error(`Unable to save the price (${response.status}).`);
      }

      reselect(await loadClinics(), selected);
      setNotice("Appointment price saved.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save.");
    } finally {
      setBusy(false);
    }
  }

  async function setActive(clinic: Clinic, isActive: boolean) {
    if (busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(`/clinics/${clinic.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: isActive }),
      });

      if (!response.ok) {
        throw new Error(`Unable to update clinic (${response.status}).`);
      }

      reselect(await loadClinics(), clinic.id);
      setNotice(
        isActive
          ? `"${clinic.name}" is open for bookings.`
          : `"${clinic.name}" is closed for bookings.`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to update.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(clinic: Clinic) {
    if (busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      await deleteRecord(adminFetch, `/clinics/${clinic.id}`);
      setSelected(null);
      await loadClinics();
      setNotice(`Deleted "${clinic.name}".`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to delete.");
    } finally {
      setBusy(false);
    }
  }

  async function addClinic(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (busy) return;

    const missing = firstMissingField(newClinic);

    if (missing) {
      setError(`${missing} is required.`);
      return;
    }

    if (!/^\d+(\.\d{1,2})?$/.test(newPrice.trim())) {
      setError("Enter the price as a number, for example 120 or 120.00.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch("/clinics", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...toPayload(newClinic),
          timezone: "America/Toronto",
          appointment_price: newPrice.trim(),
        }),
      });

      if (!response.ok) {
        throw new Error(`Unable to add the clinic (${response.status}).`);
      }

      const created = (await response.json()) as Clinic;

      await loadClinics();
      setNewClinic(emptyDetails);
      setNewPrice("");
      setAdding(false);
      choose(created);
      setNotice(`Added "${created.name}".`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to add.");
    } finally {
      setBusy(false);
    }
  }

  const selectedClinic = clinics.find((clinic) => clinic.id === selected);

  // staff see only the clinics they manage; the owner sees them all
  const visibleClinics = clinics.filter((clinic) =>
    access.canManage(clinic.id),
  );

  return (
    <main className="admin-page">
      <header className="admin-header">
        <div>
          <span className="site-eyebrow">LOCATIONS</span>
          <h1>Clinics</h1>
          <p>
            Addresses, phone numbers and the standard appointment price. All
            clinics run on Toronto time. Patient-facing details such as opening
            hours live under Clinic information.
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
        <p role="status">Loading clinics...</p>
      ) : (
        <div className="admin-columns">
          <aside className="admin-clinic-list">
            <h2>Clinics</h2>

            {visibleClinics.length === 0 && <p>No clinics yet.</p>}

            {visibleClinics.map((clinic) => (
              <button
                key={clinic.id}
                type="button"
                className={selected === clinic.id ? "selected" : ""}
                disabled={busy}
                onClick={() => choose(clinic)}
              >
                <strong>{clinic.name}</strong>
                <span>
                  {clinic.city}, {clinic.province}
                  {clinic.is_active ? "" : " — closed"}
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
                <strong>Add a clinic</strong>
              </button>
            )}
          </aside>

          <section className="admin-editor">
            {adding ? (
              <>
                <h2>Add a clinic</h2>

                <form onSubmit={(event) => void addClinic(event)}>
                  {detailFields.map(({ key, label, maxLength }) => (
                    <div className="admin-field" key={key}>
                      <label htmlFor={`new-${key}`}>{label}</label>
                      <input
                        id={`new-${key}`}
                        type="text"
                        maxLength={maxLength}
                        disabled={busy}
                        value={newClinic[key]}
                        onChange={(event) =>
                          setNewClinic((current) => ({
                            ...current,
                            [key]: event.target.value,
                          }))
                        }
                      />
                    </div>
                  ))}

                  <div className="admin-field">
                    <label htmlFor="new-price">Appointment price</label>
                    <input
                      id="new-price"
                      type="text"
                      inputMode="decimal"
                      disabled={busy}
                      value={newPrice}
                      onChange={(event) => setNewPrice(event.target.value)}
                    />
                  </div>

                  <button className="admin-save" type="submit" disabled={busy}>
                    {busy ? "Working..." : "Add clinic"}
                  </button>
                </form>
              </>
            ) : selected === null || !selectedClinic ? (
              <div className="admin-placeholder">
                <h2>Select a clinic</h2>
                <p>
                  {access.isOwner
                    ? "Choose a location to edit its address and price."
                    : "Choose a location to edit its address and phone."}
                </p>
              </div>
            ) : (
              <>
                <h2>{selectedClinic.name}</h2>
                <p>
                  {selectedClinic.is_active
                    ? "This clinic is open for bookings."
                    : "This clinic is closed for bookings."}
                </p>

                <form onSubmit={(event) => void saveDetails(event)}>
                  {detailFields.map(({ key, label, maxLength }) => (
                    <div className="admin-field" key={key}>
                      <label htmlFor={key}>{label}</label>
                      <input
                        id={key}
                        type="text"
                        maxLength={maxLength}
                        disabled={busy}
                        value={details[key]}
                        onChange={(event) =>
                          setDetails((current) => ({
                            ...current,
                            [key]: event.target.value,
                          }))
                        }
                      />
                    </div>
                  ))}

                  <button className="admin-save" type="submit" disabled={busy}>
                    {busy ? "Working..." : "Save details"}
                  </button>
                </form>

                {access.isOwner ? (
                  <div className="admin-field">
                    <label htmlFor="appointment-price">Appointment price</label>
                    <input
                      id="appointment-price"
                      type="text"
                      inputMode="decimal"
                      disabled={busy}
                      value={price}
                      onChange={(event) => setPrice(event.target.value)}
                    />

                    <div className="admin-topic-actions">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void savePrice()}
                      >
                        Save price
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          void setActive(
                            selectedClinic,
                            !selectedClinic.is_active,
                          )
                        }
                      >
                        {selectedClinic.is_active
                          ? "Close for bookings"
                          : "Open for bookings"}
                      </button>
                      <DeleteButton
                        name={selectedClinic.name}
                        disabled={busy}
                        onConfirm={() => void remove(selectedClinic)}
                      />
                    </div>
                    <p>
                      A clinic with upcoming appointments cannot be deleted.
                      Deleting removes its shifts, staff access and clinic
                      information; past appointments keep its name.
                    </p>
                  </div>
                ) : (
                  <div className="admin-field">
                    <p>
                      Appointment price: ${selectedClinic.appointment_price}.
                      Prices and opening or closing a clinic are set by the
                      practice owner.
                    </p>
                  </div>
                )}
              </>
            )}
          </section>
        </div>
      )}
    </main>
  );
}
