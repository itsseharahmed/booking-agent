import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import { patientApi, type Appointment, type Clinic } from "../api/patient";

function formatDate(date: string): string {
  return new Intl.DateTimeFormat("en-CA", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "America/Toronto",
  }).format(new Date(date));
}

export default function DashboardPage() {
  const { authenticatedFetch } = useAuth();

  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [clinics, setClinics] = useState<Clinic[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    async function loadDashboard() {
      try {
        const [bookings, locations] = await Promise.all([
          patientApi.appointments(authenticatedFetch),
          patientApi.clinics(authenticatedFetch),
        ]);

        if (!active) return;

        setAppointments(bookings);
        setClinics(locations);
      } catch (cause) {
        if (active) {
          setError(
            cause instanceof Error
              ? cause.message
              : "Unable to load dashboard.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void loadDashboard();

    return () => {
      active = false;
    };
  }, [authenticatedFetch]);

  const upcoming = useMemo(
    () =>
      appointments
        .filter(
          (appointment) =>
            appointment.status === "booked" &&
            new Date(appointment.start_at).getTime() > Date.now(),
        )
        .sort(
          (a, b) =>
            new Date(a.start_at).getTime() - new Date(b.start_at).getTime(),
        ),
    [appointments],
  );

  const nextAppointment = upcoming[0];

  const nextClinic = nextAppointment
    ? clinics.find((clinic) => clinic.id === nextAppointment.clinic_id)
    : undefined;

  return (
    <div className="site-page">
      <div className="site-page-heading">
        <span className="site-eyebrow">YOUR CARE</span>
        <h1>Your eye care, all in one place.</h1>
        <p>Manage upcoming visits, find clinics, and book appointments.</p>
      </div>

      {loading && <p role="status">Loading your dashboard...</p>}

      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}

      {!loading && !error && (
        <>
          <section className="site-feature">
            <div>
              <span className="site-eyebrow">YOUR NEXT VISIT</span>

              {nextAppointment ? (
                <>
                  <h2>{formatDate(nextAppointment.start_at)}</h2>
                  <p>
                    {nextAppointment.clinic_name ??
                      nextClinic?.name ??
                      "Clinic details unavailable"}
                  </p>
                  {nextAppointment.service_name && (
                    <p>
                      {nextAppointment.service_name}
                      {nextAppointment.optometrist_name &&
                        ` with ${nextAppointment.optometrist_name}`}
                    </p>
                  )}

                  <Link className="site-primary-link" to="/appointments">
                    View appointment <span aria-hidden="true">→</span>
                  </Link>
                </>
              ) : (
                <>
                  <h2>No upcoming appointments.</h2>
                  <p>When you're ready, we'll help you find your next visit.</p>

                  <Link className="site-primary-link" to="/assistant">
                    Book an appointment <span aria-hidden="true">→</span>
                  </Link>
                </>
              )}
            </div>

            <div className="site-feature-symbol" aria-hidden="true">
              01
            </div>
          </section>

          <div className="site-section-heading">
            <h2>At a glance</h2>
            <p>Your appointment overview.</p>
          </div>

          <div className="site-quick-grid">
            <Link to="/appointments" className="site-quick-link">
              <span className="site-quick-number">APPOINTMENTS</span>
              <h3>{upcoming.length} upcoming</h3>
              <p>Review your booked visits and appointment history.</p>
              <span className="site-quick-arrow" aria-hidden="true">
                ↗
              </span>
            </Link>

            <Link to="/clinics" className="site-quick-link">
              <span className="site-quick-number">LOCATIONS</span>
              <h3>{clinics.length} clinics</h3>
              <p>Explore available locations and clinic information.</p>
              <span className="site-quick-arrow" aria-hidden="true">
                ↗
              </span>
            </Link>
          </div>
        </>
      )}
    </div>
  );
}