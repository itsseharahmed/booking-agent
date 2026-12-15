import { useEffect, useState, type FormEvent } from "react";

import { useAdminAuth } from "../auth/AdminAuthContext";
import { useAdminAccess } from "../auth/useAdminAccess";
import type {
  AppointmentService,
  Clinic,
  Optometrist,
  WorkingSchedule,
} from "../api/patient";
import { emailNote, readEmailStatus } from "../lib/emailStatus";
import { formatPhone } from "../lib/phone";
import "./AdminKnowledgePage.css";
import "./AdminFrontDeskPage.css";

const TORONTO = "America/Toronto";

type PatientSummary = {
  id: number;
  first_name: string;
  last_name: string;
  phone: string | null;
  email: string | null;
  has_account: boolean;
};

type Slot = { start: string; end: string };

type NewPatient = {
  first_name: string;
  last_name: string;
  phone: string;
  email: string;
};

const emptyPatient: NewPatient = {
  first_name: "",
  last_name: "",
  phone: "",
  email: "",
};

// today's date in Toronto as YYYY-MM-DD, which a date input expects
function torontoToday(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TORONTO }).format(
    new Date(),
  );
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-CA", {
    hour: "numeric",
    minute: "2-digit",
    timeZone: TORONTO,
  });
}

function formatDay(iso: string): string {
  return new Date(iso).toLocaleDateString("en-CA", {
    weekday: "long",
    month: "long",
    day: "numeric",
    timeZone: TORONTO,
  });
}

// reads FastAPI's error detail, which may be a string or a list
async function errorDetail(response: Response): Promise<string | null> {
  try {
    const data = (await response.json()) as { detail?: unknown };

    if (typeof data.detail === "string") return data.detail;

    if (Array.isArray(data.detail) && data.detail.length > 0) {
      const first = data.detail[0] as { msg?: unknown };

      if (typeof first.msg === "string") {
        return first.msg.replace(/^Value error, /, "");
      }
    }
  } catch {
    // not JSON; the caller's fallback says enough
  }

  return null;
}

export default function AdminFrontDeskPage() {
  const { adminFetch } = useAdminAuth();
  const access = useAdminAccess();

  const [clinics, setClinics] = useState<Clinic[]>([]);
  const [optometrists, setOptometrists] = useState<Optometrist[]>([]);
  const [services, setServices] = useState<AppointmentService[]>([]);
  const [loading, setLoading] = useState(true);

  const [query, setQuery] = useState("");
  const [results, setResults] = useState<PatientSummary[] | null>(null);
  const [patient, setPatient] = useState<PatientSummary | null>(null);
  const [creating, setCreating] = useState(false);
  const [newPatient, setNewPatient] = useState<NewPatient>(emptyPatient);

  const [clinicId, setClinicId] = useState("");
  // doctors with an active shift at the chosen clinic
  const [doctorIds, setDoctorIds] = useState<number[]>([]);
  const [optometristId, setOptometristId] = useState("");
  const [serviceId, setServiceId] = useState("");
  const [date, setDate] = useState(torontoToday());
  const [slots, setSlots] = useState<Slot[] | null>(null);
  const [slot, setSlot] = useState<Slot | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        const [clinicResponse, optometristResponse, serviceResponse] =
          await Promise.all([
            adminFetch("/clinics?active_only=true"),
            adminFetch("/optometrists"),
            adminFetch("/services?active_only=true"),
          ]);

        if (
          !clinicResponse.ok ||
          !optometristResponse.ok ||
          !serviceResponse.ok
        ) {
          throw new Error("Unable to load clinics, optometrists and services.");
        }

        if (active) {
          setClinics((await clinicResponse.json()) as Clinic[]);
          setOptometrists((await optometristResponse.json()) as Optometrist[]);
          setServices((await serviceResponse.json()) as AppointmentService[]);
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

  // staff book only at clinics they manage
  const bookableClinics = clinics.filter((clinic) =>
    access.canManage(clinic.id),
  );

  const doctors = optometrists.filter(
    (optometrist) =>
      optometrist.is_active && doctorIds.includes(optometrist.id),
  );

  function resetSlots() {
    setSlots(null);
    setSlot(null);
  }

  async function chooseClinic(value: string) {
    setClinicId(value);
    setOptometristId("");
    setDoctorIds([]);
    resetSlots();

    if (!value) return;

    try {
      const response = await adminFetch(
        `/schedules?clinic_id=${value}&active_only=true`,
      );

      if (!response.ok) {
        throw new Error("Unable to load who works at this clinic.");
      }

      const shifts = (await response.json()) as WorkingSchedule[];

      setDoctorIds([...new Set(shifts.map((shift) => shift.optometrist_id))]);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Request failed.");
    }
  }

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (busy) return;

    if (query.trim().length < 2) {
      setError("Type at least two characters of a name or phone number.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(
        `/admin/patients?q=${encodeURIComponent(query.trim())}`,
      );

      if (!response.ok) {
        throw new Error(`Unable to search patients (${response.status}).`);
      }

      setResults((await response.json()) as PatientSummary[]);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Search failed.");
    } finally {
      setBusy(false);
    }
  }

  async function createPatient(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (busy) return;

    if (
      !newPatient.first_name.trim() ||
      !newPatient.last_name.trim() ||
      !newPatient.phone.trim()
    ) {
      setError("First name, last name and phone are required.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch("/admin/patients", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          first_name: newPatient.first_name.trim(),
          last_name: newPatient.last_name.trim(),
          phone: newPatient.phone.trim(),
          email: newPatient.email.trim() || null,
        }),
      });

      if (!response.ok) {
        throw new Error(
          (await errorDetail(response)) ??
            `Unable to add the patient (${response.status}).`,
        );
      }

      setPatient((await response.json()) as PatientSummary);
      setNewPatient(emptyPatient);
      setCreating(false);
      setResults(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to add.");
    } finally {
      setBusy(false);
    }
  }

  async function findTimes() {
    if (busy) return;

    if (!clinicId || !optometristId || !serviceId || !date) {
      setError("Choose a clinic, optometrist, service and date.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");
    resetSlots();

    try {
      const params = new URLSearchParams({
        clinic_id: clinicId,
        optometrist_id: optometristId,
        service_id: serviceId,
        appointment_date: date,
      });
      const response = await adminFetch(`/availability?${params.toString()}`);

      if (!response.ok) {
        throw new Error(`Unable to load times (${response.status}).`);
      }

      const data = (await response.json()) as { slots: Slot[] };

      setSlots(data.slots);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Request failed.");
    } finally {
      setBusy(false);
    }
  }

  async function book() {
    if (busy || !patient || !slot) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch("/admin/appointments", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          patient_id: patient.id,
          clinic_id: Number(clinicId),
          optometrist_id: Number(optometristId),
          service_id: Number(serviceId),
          start_at: slot.start,
        }),
      });

      if (response.status === 409) {
        // someone else took it while the front desk was on the phone
        setSlot(null);
        await refreshTimes();
        throw new Error("That time was just taken. Choose another.");
      }

      if (!response.ok) {
        throw new Error(
          (await errorDetail(response)) ??
            `Unable to book (${response.status}).`,
        );
      }

      const doctor = doctors.find((item) => item.id === Number(optometristId));
      const clinic = clinics.find((item) => item.id === Number(clinicId));
      // tells the desk whether to read the details out on the phone
      const note = emailNote("booking", await readEmailStatus(response));

      setNotice(
        `Booked ${patient.first_name} ${patient.last_name} on ` +
          `${formatDay(slot.start)} at ${formatTime(slot.start)}` +
          `${doctor ? ` with ${doctor.first_name} ${doctor.last_name}` : ""}` +
          `${clinic ? ` at ${clinic.name}` : ""}.` +
          `${note ? ` ${note}` : ""}`,
      );

      // start the next call from a clean slate, so the next booking can
      // never go to this patient by mistake
      setPatient(null);
      setQuery("");
      setResults(null);
      resetSlots();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to book.");
    } finally {
      setBusy(false);
    }
  }

  // reloads times without clearing the message the caller is about to show
  async function refreshTimes() {
    const params = new URLSearchParams({
      clinic_id: clinicId,
      optometrist_id: optometristId,
      service_id: serviceId,
      appointment_date: date,
    });
    const response = await adminFetch(`/availability?${params.toString()}`);

    if (response.ok) {
      setSlots(((await response.json()) as { slots: Slot[] }).slots);
    }
  }

  return (
    <main className="admin-page">
      <header className="admin-header">
        <div>
          <span className="site-eyebrow">PHONE AND WALK-IN</span>
          <h1>Front desk</h1>
          <p>
            Book for a patient who calls or walks in. Find them first: a
            returning patient already has a record, and family members often
            share one phone number.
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
          Could not load your account details, so booking is turned off. Reload
          the page to try again.
        </p>
      )}

      {loading || !access.ready ? (
        <p role="status">Loading...</p>
      ) : (
        <section className="admin-editor">
          <div className="front-desk-step">
            <h2>1. Patient</h2>

            {patient ? (
              <div className="front-desk-chosen">
                <div>
                  <strong>
                    {patient.first_name} {patient.last_name}
                  </strong>{" "}
                  <span>
                    {formatPhone(patient.phone)}
                    {patient.email ? ` · ${patient.email}` : ""}
                  </span>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setPatient(null);
                    resetSlots();
                  }}
                >
                  Change patient
                </button>
              </div>
            ) : creating ? (
              <form onSubmit={(event) => void createPatient(event)}>
                <div className="admin-field">
                  <label htmlFor="new-first">First name</label>
                  <input
                    id="new-first"
                    type="text"
                    maxLength={100}
                    disabled={busy}
                    value={newPatient.first_name}
                    onChange={(event) =>
                      setNewPatient((current) => ({
                        ...current,
                        first_name: event.target.value,
                      }))
                    }
                  />

                  <label htmlFor="new-last">Last name</label>
                  <input
                    id="new-last"
                    type="text"
                    maxLength={100}
                    disabled={busy}
                    value={newPatient.last_name}
                    onChange={(event) =>
                      setNewPatient((current) => ({
                        ...current,
                        last_name: event.target.value,
                      }))
                    }
                  />

                  <label htmlFor="new-phone">Phone</label>
                  <input
                    id="new-phone"
                    type="tel"
                    maxLength={30}
                    disabled={busy}
                    value={newPatient.phone}
                    onChange={(event) =>
                      setNewPatient((current) => ({
                        ...current,
                        phone: event.target.value,
                      }))
                    }
                  />

                  <label htmlFor="new-email">Email (optional)</label>
                  <input
                    id="new-email"
                    type="email"
                    maxLength={254}
                    disabled={busy}
                    value={newPatient.email}
                    onChange={(event) =>
                      setNewPatient((current) => ({
                        ...current,
                        email: event.target.value,
                      }))
                    }
                  />
                </div>

                <div className="admin-topic-actions">
                  <button type="submit" disabled={busy}>
                    Add patient
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setCreating(false)}
                  >
                    Back to search
                  </button>
                </div>
              </form>
            ) : (
              <>
                <form onSubmit={(event) => void search(event)}>
                  <div className="admin-field">
                    <label htmlFor="patient-search">Name or phone number</label>
                    <input
                      id="patient-search"
                      type="search"
                      maxLength={100}
                      disabled={busy}
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                    />
                  </div>

                  <div className="admin-topic-actions">
                    <button type="submit" disabled={busy}>
                      Search
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        setCreating(true);
                        setError("");
                      }}
                    >
                      New patient
                    </button>
                  </div>
                </form>

                {results !== null &&
                  (results.length === 0 ? (
                    <p>No patients found. Check the spelling, or add them.</p>
                  ) : (
                    <div className="front-desk-results">
                      {results.map((result) => (
                        <button
                          key={result.id}
                          type="button"
                          disabled={busy}
                          onClick={() => setPatient(result)}
                        >
                          <strong>
                            {result.first_name} {result.last_name}
                          </strong>
                          <span>
                            {formatPhone(result.phone)}
                            {result.email ? ` · ${result.email}` : ""}
                            {result.has_account ? " · books online" : ""}
                          </span>
                        </button>
                      ))}
                    </div>
                  ))}
              </>
            )}
          </div>

          <div className="front-desk-step">
            <h2>2. Appointment</h2>

            {!patient ? (
              <p>Choose or add a patient first.</p>
            ) : bookableClinics.length === 0 ? (
              <p>You do not manage any open clinics.</p>
            ) : (
              <>
                <div className="admin-field">
                  <label htmlFor="book-clinic">Clinic</label>
                  <select
                    id="book-clinic"
                    disabled={busy}
                    value={clinicId}
                    onChange={(event) => void chooseClinic(event.target.value)}
                  >
                    <option value="">Choose a clinic</option>
                    {bookableClinics.map((clinic) => (
                      <option key={clinic.id} value={String(clinic.id)}>
                        {clinic.name}
                      </option>
                    ))}
                  </select>

                  <label htmlFor="book-optometrist">Optometrist</label>
                  <select
                    id="book-optometrist"
                    disabled={busy || !clinicId}
                    value={optometristId}
                    onChange={(event) => {
                      setOptometristId(event.target.value);
                      resetSlots();
                    }}
                  >
                    <option value="">
                      {clinicId && doctors.length === 0
                        ? "No one has shifts here"
                        : "Choose an optometrist"}
                    </option>
                    {doctors.map((doctor) => (
                      <option key={doctor.id} value={String(doctor.id)}>
                        {doctor.first_name} {doctor.last_name}
                      </option>
                    ))}
                  </select>

                  <label htmlFor="book-service">Service</label>
                  <select
                    id="book-service"
                    disabled={busy}
                    value={serviceId}
                    onChange={(event) => {
                      setServiceId(event.target.value);
                      resetSlots();
                    }}
                  >
                    <option value="">Choose a service</option>
                    {services.map((service) => (
                      <option key={service.id} value={String(service.id)}>
                        {service.name}
                      </option>
                    ))}
                  </select>

                  <label htmlFor="book-date">Date</label>
                  <input
                    id="book-date"
                    type="date"
                    min={torontoToday()}
                    disabled={busy}
                    value={date}
                    onChange={(event) => {
                      setDate(event.target.value);
                      resetSlots();
                    }}
                  />
                </div>

                <button
                  className="admin-save"
                  type="button"
                  disabled={busy}
                  onClick={() => void findTimes()}
                >
                  Show available times
                </button>

                {slots !== null &&
                  (slots.length === 0 ? (
                    <p>No times left that day. Try another date.</p>
                  ) : (
                    <div className="front-desk-slots">
                      {slots.map((item) => (
                        <button
                          key={item.start}
                          type="button"
                          className={
                            slot?.start === item.start ? "selected" : ""
                          }
                          disabled={busy}
                          onClick={() => setSlot(item)}
                        >
                          {formatTime(item.start)}
                        </button>
                      ))}
                    </div>
                  ))}

                {slot && (
                  <button
                    className="admin-save"
                    type="button"
                    disabled={busy}
                    onClick={() => void book()}
                  >
                    {busy
                      ? "Booking..."
                      : `Book ${formatTime(slot.start)} on ${formatDay(slot.start)}`}
                  </button>
                )}
              </>
            )}
          </div>
        </section>
      )}
    </main>
  );
}