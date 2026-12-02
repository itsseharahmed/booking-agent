import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { useAdminAuth } from "../auth/AdminAuthContext";
import type { Clinic } from "../api/patient";
import "./AdminKnowledgePage.css";

type KnowledgeFields = {
  hours_info: string,
  insurance_info: string;
  parking_info: string;
  accessibility_info: string;
  appointment_policy: string;
  additional_info: string;
};

const emptyFields: KnowledgeFields = {
  hours_info: "",
  insurance_info: "",
  parking_info: "",
  accessibility_info: "",
  appointment_policy: "",
  additional_info: "",
};

const fields: { key: keyof KnowledgeFields; label: string }[] = [
  { key: "hours_info", label: "Opening hours"},
  { key: "insurance_info", label: "Insurance information" },
  { key: "parking_info", label: "Parking" },
  { key: "accessibility_info", label: "Accessibility" },
  { key: "appointment_policy", label: "Appointment policy" },
  { key: "additional_info", label: "Additional information" },
];

export default function AdminKnowledgePage() {
  const { adminFetch, logout } = useAdminAuth();
  const navigate = useNavigate();

  const [clinics, setClinics] = useState<Clinic[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [values, setValues] = useState<KnowledgeFields>(emptyFields);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;

    async function loadClinics() {
      try {
        const response = await adminFetch(
          "/clinics?active_only=false",
        );

        if (!response.ok) {
          throw new Error("Unable to load clinics.");
        }

        const data = (await response.json()) as Clinic[];

        if (active) setClinics(data);
      } catch (cause) {
        if (active) {
          setError(
            cause instanceof Error ? cause.message : "Request failed.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void loadClinics();

    return () => {
      active = false;
    };
  }, [adminFetch]);

  async function chooseClinic(clinicId: number) {
    setSelectedId(clinicId);
    setValues({ ...emptyFields });
    setError("");
    setNotice("");
    setBusy(true);

    try {
      const response = await adminFetch(
        `/admin/clinics/${clinicId}/knowledge`,
      );

      if (response.status === 404) {
        //the clinic has no knowledge record yet
        return;
      }

      if (!response.ok) {
        throw new Error("Unable to load clinic information.");
      }

      const data = (await response.json()) as Partial<KnowledgeFields>;

      setValues({
        hours_info: data.hours_info ?? "",
        insurance_info: data.insurance_info ?? "",
        parking_info: data.parking_info ?? "",
        accessibility_info: data.accessibility_info ?? "",
        appointment_policy: data.appointment_policy ?? "",
        additional_info: data.additional_info ?? "",
      });
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "Unable to load details.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (selectedId === null || busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(
        `/admin/clinics/${selectedId}/knowledge`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(
            Object.fromEntries(
              Object.entries(values).map(([key, value]) => [
                key,
                value.trim() || null,
              ]),
            ),
          ),
        },
      );

      if (!response.ok) {
        throw new Error(`Unable to save clinic information (${response.status}).`);
      }

      setNotice("Clinic information saved successfully.");
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "Unable to save.",
      );
    } finally {
      setBusy(false);
    }
  }

  function signOut() {
    logout();
    navigate("/admin/login", { replace: true });
  }

  return (
    <main className="admin-page">
      <header className="admin-header">
        <div>
          <span className="site-eyebrow">OPTOMETRY ADMINISTRATION</span>
          <h1>Clinic information</h1>
          <p>Keep patient-facing clinic information current.</p>
        </div>

        <button type="button" onClick={signOut}>
          Sign out
        </button>
      </header>

      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="success" role="status">{notice}</p>}

      {loading ? (
        <p role="status">Loading clinics...</p>
      ) : (
        <div className="admin-columns">
          <aside className="admin-clinic-list">
            <h2>Clinics</h2>

            {clinics.length === 0 && <p>No clinics found.</p>}

            {clinics.map((clinic) => (
              <button
                key={clinic.id}
                type="button"
                className={selectedId === clinic.id ? "selected" : ""}
                disabled={busy}
                onClick={() => void chooseClinic(clinic.id)}
              >
                <strong>{clinic.name}</strong>
                <span>{clinic.city}, {clinic.province}</span>
              </button>
            ))}
          </aside>

          <section className="admin-editor">
            {selectedId === null ? (
              <div className="admin-placeholder">
                <h2>Select a clinic</h2>
                <p>Choose a clinic to view and edit its information.</p>
              </div>
            ) : (
              <>
                <h2>
                  {clinics.find((clinic) => clinic.id === selectedId)?.name}
                </h2>
                <p>
                  These details may be shown to patients and used by the
                  booking assistant.
                </p>

                <form onSubmit={(event) => void save(event)}>
                  {fields.map(({ key, label }) => (
                    <div className="admin-field" key={key}>
                      <label htmlFor={key}>{label}</label>
                      <textarea
                        id={key}
                        rows={3}
                        maxLength={2000}
                        disabled={busy}
                        value={values[key]}
                        onChange={(event) =>
                          setValues((current) => ({
                            ...current,
                            [key]: event.target.value,
                          }))
                        }
                      />
                    </div>
                  ))}

                  <button
                    className="admin-save"
                    type="submit"
                    disabled={busy}
                  >
                    {busy ? "Working..." : "Save changes"}
                  </button>
                </form>
              </>
            )}
          </section>
        </div>
      )}
    </main>
  );
}