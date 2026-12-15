import { useCallback, useEffect, useState } from "react";

import { useAdminAuth } from "../auth/AdminAuthContext";
import "./AdminKnowledgePage.css";
import "./AdminActivityPage.css";

type Clinic = {
  id: number;
  name: string;
};

type AuditEvent = {
  id: number;
  occurred_at: string;
  actor_type: "patient" | "admin";
  actor_label: string;
  action: string;
  summary: string;
  details: Record<string, unknown>;
};

type AuditPage = {
  events: AuditEvent[];
  next_before_id: number | null;
};

const CATEGORIES = [
  { value: "", label: "Everything" },
  { value: "appointment", label: "Appointments" },
  { value: "patient", label: "Patients" },
  { value: "clinic", label: "Clinics" },
  { value: "schedule", label: "Schedules" },
  { value: "optometrist", label: "Optometrists" },
  { value: "service", label: "Services" },
  { value: "invite", label: "Team" },
];

const CHANNELS: Record<string, string> = {
  online: "online",
  assistant: "through the assistant",
  front_desk: "at the front desk",
};

// always Toronto time, wherever the owner happens to be reading from
const timeFormat = new Intl.DateTimeFormat("en-CA", {
  timeZone: "America/Toronto",
  month: "short",
  day: "numeric",
  year: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

// "Amina Khan (patient), through the assistant"
function who(event: AuditEvent): string {
  const role = event.actor_type === "patient" ? "patient" : "admin";
  const channel = CHANNELS[String(event.details.channel ?? "")];

  return `${event.actor_label} (${role})${channel ? `, ${channel}` : ""}`;
}

export default function AdminActivityPage() {
  const { adminFetch } = useAdminAuth();

  const [clinics, setClinics] = useState<Clinic[]>([]);
  const [clinicId, setClinicId] = useState("");
  const [category, setCategory] = useState("");
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [nextBeforeId, setNextBeforeId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState("");

  // fetches only; callers decide whether the answer is still wanted
  const fetchPage = useCallback(
    async (beforeId: number | null): Promise<AuditPage | null> => {
      const params = new URLSearchParams();

      if (clinicId) params.set("clinic_id", clinicId);
      if (category) params.set("category", category);
      if (beforeId !== null) params.set("before_id", String(beforeId));

      const query = params.toString();
      const response = await adminFetch(
        query ? `/admin/audit?${query}` : "/admin/audit",
      );

      if (response.status === 403) return null;

      if (!response.ok) {
        throw new Error(`Unable to load activity (${response.status}).`);
      }

      return (await response.json()) as AuditPage;
    },
    [adminFetch, clinicId, category],
  );

  useEffect(() => {
    let active = true;

    async function loadClinics() {
      try {
        const response = await adminFetch("/clinics");

        if (response.ok && active) {
          setClinics((await response.json()) as Clinic[]);
        }
      } catch {
        // the clinic filter is optional; the log still loads without it
      }
    }

    void loadClinics();

    return () => {
      active = false;
    };
  }, [adminFetch]);

  useEffect(() => {
    // a slow answer for an earlier filter must not replace a newer one
    let active = true;

    async function load() {
      try {
        const page = await fetchPage(null);

        if (!active) return;

        if (page === null) {
          setForbidden(true);
          return;
        }

        setError("");
        setEvents(page.events);
        setNextBeforeId(page.next_before_id);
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
  }, [fetchPage]);

  async function loadOlder() {
    if (nextBeforeId === null || loadingMore) return;

    setLoadingMore(true);

    try {
      const page = await fetchPage(nextBeforeId);

      if (page !== null) {
        setEvents((current) => [...current, ...page.events]);
        setNextBeforeId(page.next_before_id);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Request failed.");
    } finally {
      setLoadingMore(false);
    }
  }

  if (forbidden) {
    return (
      <main className="admin-page">
        <header className="admin-header">
          <div>
            <span className="site-eyebrow">ACTIVITY</span>
            <h1>Activity</h1>
            <p>Only the practice owner can see the activity log.</p>
          </div>
        </header>
      </main>
    );
  }

  return (
    <main className="admin-page">
      <header className="admin-header">
        <div>
          <span className="site-eyebrow">ACTIVITY</span>
          <h1>Activity</h1>
          <p>
            Who booked, cancelled or changed what, newest first. Entries are
            permanent and cannot be edited.
          </p>
        </div>
      </header>

      <section className="admin-editor">
        <div className="activity-controls">
          <label>
            Clinic
            <select
              value={clinicId}
              onChange={(event) => setClinicId(event.target.value)}
            >
              <option value="">All clinics</option>
              {clinics.map((clinic) => (
                <option key={clinic.id} value={String(clinic.id)}>
                  {clinic.name}
                </option>
              ))}
            </select>
          </label>

          <label>
            Show
            <select
              value={category}
              onChange={(event) => setCategory(event.target.value)}
            >
              {CATEGORIES.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
        </div>

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}

        {loading ? (
          <p role="status">Loading activity...</p>
        ) : events.length === 0 ? (
          <p>Nothing recorded yet.</p>
        ) : (
          <ul className="activity-list">
            {events.map((event) => (
              <li key={event.id}>
                <time dateTime={event.occurred_at}>
                  {timeFormat.format(new Date(event.occurred_at))}
                </time>
                <div>
                  {event.summary}
                  <span className="activity-who">By {who(event)}</span>
                </div>
              </li>
            ))}
          </ul>
        )}

        {nextBeforeId !== null && (
          <button
            className="admin-save activity-more"
            type="button"
            disabled={loadingMore}
            onClick={() => void loadOlder()}
          >
            {loadingMore ? "Loading..." : "Load older"}
          </button>
        )}
      </section>
    </main>
  );
}
