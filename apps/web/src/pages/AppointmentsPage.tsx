import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import {
  patientApi,
  type Appointment,
  type AppointmentService,
  type Clinic,
} from "../api/patient";

type Tab = "upcoming" | "history";

type CancellationConfirmation = {
  confirmation_token: string;
  action: "cancel";
  expires_in_seconds: number;
  details: {
    appointment_id: number;
  };
};

type PendingCancellation = {
  appointment: Appointment;
  confirmation: CancellationConfirmation;
  approved: boolean;
};

function formatDate(value: string): string {
  return new Intl.DateTimeFormat("en-CA", {
    dateStyle: "full",
    timeStyle: "short",
    timeZone: "America/Toronto",
  }).format(new Date(value));
}

function formatPrice(value: string): string {
  return new Intl.NumberFormat("en-CA", {
    style: "currency",
    currency: "CAD",
  }).format(Number(value));
}

function isUpcoming(appointment: Appointment): boolean {
  return (
    appointment.status === "booked" &&
    new Date(appointment.start_at).getTime() > Date.now()
  );
}

export default function AppointmentsPage() {
  const { authenticatedFetch } = useAuth();

  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [clinics, setClinics] = useState<Clinic[]>([]);
  const [services, setServices] = useState<AppointmentService[]>([]);

  const [tab, setTab] = useState<Tab>("upcoming");
  const [pending, setPending] = useState<PendingCancellation | null>(null);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        const [bookings, locations, catalog] = await Promise.all([
          patientApi.appointments(authenticatedFetch),
          patientApi.clinics(authenticatedFetch),
          patientApi.services(authenticatedFetch),
        ]);

        if (!active) return;

        setAppointments(bookings);
        setClinics(locations);
        setServices(catalog);
      } catch (cause) {
        if (active) {
          setError(
            cause instanceof Error
              ? cause.message
              : "Unable to load appointments.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void load();

    return () => {
      active = false;
    };
  }, [authenticatedFetch]);

  const upcoming = appointments
    .filter(isUpcoming)
    .sort(
      (a, b) => new Date(a.start_at).getTime() - new Date(b.start_at).getTime(),
    );

  const history = appointments
    .filter((appointment) => !isUpcoming(appointment))
    .sort(
      (a, b) => new Date(b.start_at).getTime() - new Date(a.start_at).getTime(),
    );

  const visible = tab === "upcoming" ? upcoming : history;

  function getClinic(id: number): Clinic | undefined {
    return clinics.find((clinic) => clinic.id === id);
  }

  function getService(id: number): AppointmentService | undefined {
    return services.find((service) => service.id === id);
  }

  // names come with the appointment; the lists are a fallback for an
  // older server. Never an id: the patient has no use for one.
  function serviceName(appointment: Appointment): string {
    return (
      appointment.service_name ??
      getService(appointment.service_id)?.name ??
      "Appointment"
    );
  }

  function clinicName(appointment: Appointment): string {
    return (
      appointment.clinic_name ??
      getClinic(appointment.clinic_id)?.name ??
      "Clinic details unavailable"
    );
  }

  function optometristName(appointment: Appointment): string {
    return appointment.optometrist_name ?? "Optometrist details unavailable";
  }

  function visitLabel(appointment: Appointment): string {
    if (isUpcoming(appointment)) return "UPCOMING VISIT";

    return appointment.status === "cancelled"
      ? "CANCELLED VISIT"
      : "PAST VISIT";
  }

  async function post<T>(path: string, body?: unknown): Promise<T> {
    const response = await authenticatedFetch(path, {
      method: "POST",
      ...(body === undefined
        ? {}
        : {
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }),
    });

    if (!response.ok) {
      let detail = `Request failed (${response.status}).`;

      try {
        const payload = (await response.json()) as {
          detail?: unknown;
        };

        if (typeof payload.detail === "string") {
          detail = payload.detail;
        }
      } catch {
        //keep the generic error
      }

      throw new Error(detail);
    }

    return (await response.json()) as T;
  }

  async function prepareCancellation(appointment: Appointment) {
    if (busy || !isUpcoming(appointment)) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const confirmation = await post<CancellationConfirmation>(
        "/agent/confirmations/cancel",
        { appointment_id: appointment.id },
      );

      if (
        confirmation.action !== "cancel" ||
        confirmation.details.appointment_id !== appointment.id
      ) {
        throw new Error("Confirmation details do not match.");
      }

      setPending({
        appointment,
        confirmation,
        approved: false,
      });
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Unable to prepare cancellation.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function approveCancellation() {
    if (!pending || busy) return;

    setBusy(true);
    setError("");

    try {
      const result = await post<{ approved: boolean }>(
        `/agent/confirmations/${encodeURIComponent(
          pending.confirmation.confirmation_token,
        )}/approve`,
      );

      if (!result.approved) {
        throw new Error("Cancellation was not approved.");
      }

      setPending({ ...pending, approved: true });
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Unable to approve cancellation.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function executeCancellation() {
    if (!pending || !pending.approved || busy) return;

    setBusy(true);
    setError("");

    const appointmentId = pending.appointment.id;
    const cancelled = pending.appointment;

    try {
      const result = await post<{
        appointment_id: number;
        status: string;
        cancelled_at?: string | null;
      }>(
        `/agent/confirmations/${encodeURIComponent(
          pending.confirmation.confirmation_token,
        )}/execute/cancel`,
      );

      if (
        result.appointment_id !== appointmentId ||
        result.status !== "cancelled"
      ) {
        throw new Error("Unexpected cancellation response.");
      }

      setAppointments((previous) =>
        previous.map((appointment) =>
          appointment.id === appointmentId
            ? {
                ...appointment,
                status: "cancelled",
                cancelled_at: result.cancelled_at ?? null,
              }
            : appointment,
        ),
      );

      setPending(null);
      setNotice(
        `Your ${serviceName(cancelled)} on ${formatDate(cancelled.start_at)} was cancelled.`,
      );
      setTab("history");
    } catch {
      //an uncertain response must not trigger another write
      setPending(null);
      setError(
        "The cancellation result could not be confirmed. " +
          "Check your appointment status before trying again.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="site-page appointments-page">
      <div className="site-page-heading">
        <span className="site-eyebrow">YOUR VISITS</span>
        <h1>My appointments</h1>
        <p>
          Review your visits, check booking details, and manage upcoming
          appointments.
        </p>
      </div>

      {notice && (
        <p role="status" className="success">
          {notice}
        </p>
      )}

      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}

      {loading ? (
        <p role="status">Loading your appointments...</p>
      ) : (
        <>
          <div
            className="appointment-tabs"
            role="group"
            aria-label="Appointment filter"
          >
            <button
              type="button"
              className={tab === "upcoming" ? "active" : ""}
              aria-pressed={tab === "upcoming"}
              onClick={() => setTab("upcoming")}
            >
              Upcoming ({upcoming.length})
            </button>

            <button
              type="button"
              className={tab === "history" ? "active" : ""}
              aria-pressed={tab === "history"}
              onClick={() => setTab("history")}
            >
              History ({history.length})
            </button>
          </div>

          {visible.length === 0 ? (
            <section className="appointment-empty">
              <h2>
                {tab === "upcoming"
                  ? "No upcoming appointments"
                  : "No appointment history"}
              </h2>

              <p>
                {tab === "upcoming"
                  ? "When you're ready, we can help you schedule a visit."
                  : "Your previous and cancelled appointments will appear here."}
              </p>

              {tab === "upcoming" && (
                <Link className="site-primary-link" to="/assistant">
                  Book an appointment
                </Link>
              )}
            </section>
          ) : (
            <div className="appointment-list">
              {visible.map((appointment) => {
                return (
                  <article key={appointment.id} className="appointment-item">
                    <div className="appointment-item-header">
                      <span className="site-eyebrow">
                        {visitLabel(appointment)}
                      </span>

                      <span
                        className={`appointment-status ${
                          appointment.status === "booked"
                            ? "is-booked"
                            : "is-cancelled"
                        }`}
                      >
                        {appointment.status === "booked"
                          ? "Booked"
                          : "Cancelled"}
                      </span>
                    </div>

                    <h2>{serviceName(appointment)}</h2>

                    <dl className="appointment-info">
                      <div>
                        <dt>Date and time</dt>
                        <dd>{formatDate(appointment.start_at)}</dd>
                      </div>

                      <div>
                        <dt>Clinic</dt>
                        <dd>{clinicName(appointment)}</dd>
                      </div>

                      <div>
                        <dt>Optometrist</dt>
                        <dd>{optometristName(appointment)}</dd>
                      </div>

                      <div>
                        <dt>Appointment price</dt>
                        <dd>{formatPrice(appointment.appointment_price)}</dd>
                      </div>
                    </dl>

                    {isUpcoming(appointment) && (
                      <div className="appointment-item-footer">
                        <button
                          type="button"
                          className="appointment-cancel-button"
                          disabled={busy || pending !== null}
                          onClick={() => void prepareCancellation(appointment)}
                        >
                          Cancel appointment
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </>
      )}

      {pending && (
        <section
          className="appointment-confirmation"
          aria-label="Cancellation review"
        >
          <span className="site-eyebrow">CONFIRMATION REQUIRED</span>

          <h2>Cancel this appointment?</h2>

          <p>
            {serviceName(pending.appointment)} at{" "}
            {clinicName(pending.appointment)}
          </p>

          <p>{formatDate(pending.appointment.start_at)}</p>

          <p>This action requires your explicit approval.</p>

          {!pending.approved ? (
            <button
              type="button"
              disabled={busy}
              onClick={() => void approveCancellation()}
            >
              Approve cancellation
            </button>
          ) : (
            <button
              type="button"
              disabled={busy}
              onClick={() => void executeCancellation()}
            >
              Confirm cancellation
            </button>
          )}

          <button
            type="button"
            className="appointment-dismiss-button"
            disabled={busy}
            onClick={() => setPending(null)}
          >
            Keep appointment
          </button>
        </section>
      )}
    </div>
  );
}
