import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAdminAuth } from "../auth/AdminAuthContext";
import DeleteButton from "../components/DeleteButton";
import { deleteRecord } from "../lib/deleteRecord";
import "./AdminKnowledgePage.css";

type Service = {
  id: number;
  name: string;
  summary: string | null;
  description: string | null;
  is_active: boolean;
};

type Draft = {
  name: string;
  summary: string;
  description: string;
};

const emptyDraft: Draft = { name: "", summary: "", description: "" };

export default function AdminServicesPage() {
  const { adminFetch } = useAdminAuth();

  const [services, setServices] = useState<Service[]>([]);
  const [drafts, setDrafts] = useState<Record<number, Draft>>({});
  const [newService, setNewService] = useState<Draft>(emptyDraft);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadServices = useCallback(async () => {
    const response = await adminFetch("/services?active_only=false");

    if (!response.ok) {
      throw new Error("Unable to load services.");
    }

    const data = (await response.json()) as Service[];

    setServices(data);
    setDrafts(
      Object.fromEntries(
        data.map((service) => [
          service.id,
          {
            name: service.name,
            summary: service.summary ?? "",
            description: service.description ?? "",
          },
        ]),
      ),
    );
  }, [adminFetch]);

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        await loadServices();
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
  }, [loadServices]);

  function updateDraft(id: number, field: keyof Draft, value: string) {
    setDrafts((current) => ({
      ...current,
      [id]: { ...current[id], [field]: value },
    }));
  }

  async function save(service: Service) {
    const draft = drafts[service.id];

    if (busy || !draft) return;

    if (!draft.name.trim()) {
      setError("A service needs a name.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(`/services/${service.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: draft.name.trim(),
          summary: draft.summary.trim() || null,
          description: draft.description.trim() || null,
        }),
      });

      if (!response.ok) {
        throw new Error(`Unable to save service (${response.status}).`);
      }

      await loadServices();
      setNotice(`Saved "${draft.name.trim()}".`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save.");
    } finally {
      setBusy(false);
    }
  }

  async function setActive(service: Service, isActive: boolean) {
    if (busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(`/services/${service.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: isActive }),
      });

      if (!response.ok) {
        throw new Error(`Unable to update service (${response.status}).`);
      }

      await loadServices();
      setNotice(
        isActive
          ? `"${service.name}" is now bookable.`
          : `"${service.name}" is no longer offered.`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to update.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(service: Service) {
    if (busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      await deleteRecord(adminFetch, `/services/${service.id}`);
      await loadServices();
      setNotice(`Deleted "${service.name}".`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to delete.");
    } finally {
      setBusy(false);
    }
  }

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (busy) return;

    if (!newService.name.trim()) {
      setError("A service needs a name.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch("/services", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: newService.name.trim(),
          summary: newService.summary.trim() || null,
          description: newService.description.trim() || null,
        }),
      });

      if (!response.ok) {
        throw new Error(`Unable to add service (${response.status}).`);
      }

      await loadServices();
      setNewService(emptyDraft);
      setNotice(`Added "${newService.name.trim()}".`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to add.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="admin-page">
      <header className="admin-header">
        <div>
          <span className="site-eyebrow">BOOKABLE CATALOGUE</span>
          <h1>Services</h1>
          <p>
            The summary is the single line patients see when they ask what is
            offered. The description is given when they ask about one service.
            Only active services can be booked. A service with upcoming
            appointments cannot be deleted; past appointments keep its name.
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

      {loading ? (
        <p role="status">Loading services...</p>
      ) : (
        <section className="admin-editor">
          {services.length === 0 && <p>No services yet.</p>}

          {services.map((service) => (
            <div className="admin-field" key={service.id}>
              <label htmlFor={`name-${service.id}`}>
                {service.is_active ? "Offered" : "Not offered"}
              </label>
              <input
                id={`name-${service.id}`}
                type="text"
                maxLength={150}
                disabled={busy}
                value={drafts[service.id]?.name ?? ""}
                onChange={(event) =>
                  updateDraft(service.id, "name", event.target.value)
                }
              />

              <label htmlFor={`summary-${service.id}`}>One-line summary</label>
              <input
                id={`summary-${service.id}`}
                type="text"
                maxLength={200}
                disabled={busy}
                value={drafts[service.id]?.summary ?? ""}
                onChange={(event) =>
                  updateDraft(service.id, "summary", event.target.value)
                }
              />

              <label htmlFor={`description-${service.id}`}>
                Full description
              </label>
              <textarea
                id={`description-${service.id}`}
                rows={3}
                disabled={busy}
                value={drafts[service.id]?.description ?? ""}
                onChange={(event) =>
                  updateDraft(service.id, "description", event.target.value)
                }
              />

              <div className="admin-topic-actions">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void save(service)}
                >
                  Save
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void setActive(service, !service.is_active)}
                >
                  {service.is_active ? "Stop offering" : "Offer again"}
                </button>
                <DeleteButton
                  name={service.name}
                  disabled={busy}
                  onConfirm={() => void remove(service)}
                />
              </div>
            </div>
          ))}

          <h2>Add a service</h2>

          <form onSubmit={(event) => void add(event)}>
            <div className="admin-field">
              <label htmlFor="new-service-name">Name</label>
              <input
                id="new-service-name"
                type="text"
                maxLength={150}
                disabled={busy}
                value={newService.name}
                onChange={(event) =>
                  setNewService((current) => ({
                    ...current,
                    name: event.target.value,
                  }))
                }
              />

              <label htmlFor="new-service-summary">One-line summary</label>
              <input
                id="new-service-summary"
                type="text"
                maxLength={200}
                disabled={busy}
                value={newService.summary}
                onChange={(event) =>
                  setNewService((current) => ({
                    ...current,
                    summary: event.target.value,
                  }))
                }
              />

              <label htmlFor="new-service-description">Full description</label>
              <textarea
                id="new-service-description"
                rows={3}
                disabled={busy}
                value={newService.description}
                onChange={(event) =>
                  setNewService((current) => ({
                    ...current,
                    description: event.target.value,
                  }))
                }
              />
            </div>

            <button className="admin-save" type="submit" disabled={busy}>
              {busy ? "Working..." : "Add service"}
            </button>
          </form>
        </section>
      )}
    </main>
  );
}