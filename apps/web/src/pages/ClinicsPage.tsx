import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import {
  patientApi,
  type AppointmentService,
  type Clinic,
  type ClinicKnowledge,
} from "../api/patient";

export default function ClinicsPage() {
  const { authenticatedFetch } = useAuth();

  const [clinics, setClinics] = useState<Clinic[]>([]);
  const [services, setServices] = useState<AppointmentService[]>([]);
  const [selectedClinic, setSelectedClinic] = useState<number | null>(null);
  const [knowledge, setKnowledge] = useState<ClinicKnowledge | null>(null);
  const [loading, setLoading] = useState(true);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    async function loadClinics() {
      try {
        const [locations, catalog] = await Promise.all([
          patientApi.clinics(authenticatedFetch),
          patientApi.services(authenticatedFetch),
        ]);

        if (!active) return;

        setClinics(locations);
        setServices(catalog);
      } catch (cause) {
        if (active) {
          setError(
            cause instanceof Error ? cause.message : "Unable to load clinics.",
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
  }, [authenticatedFetch]);

  async function viewDetails(clinicId: number) {
    if (selectedClinic === clinicId) {
      setSelectedClinic(null);
      setKnowledge(null);
      return;
    }

    setSelectedClinic(clinicId);
    setKnowledge(null);
    setDetailsLoading(true);
    setError("");

    try {
      const information = await patientApi.clinicKnowledge(
        authenticatedFetch,
        clinicId,
      );

      setKnowledge(information);
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Unable to load clinic details.",
      );
    } finally {
      setDetailsLoading(false);
    }
  }

  return (
    <div className="site-page">
      <div className="site-page-heading">
        <span className="site-eyebrow">OUR LOCATIONS</span>
        <h1>Find a clinic.</h1>
        <p>
          Explore clinic locations, services, and helpful information before
          booking your visit.
        </p>
      </div>

      {loading && <p role="status">Loading clinics...</p>}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}

      {!loading && clinics.length === 0 && !error && (
        <p>No active clinics are currently available.</p>
      )}

      <div className="clinic-directory">
        {clinics.map((clinic) => (
          <article key={clinic.id} className="clinic-entry">
            <div className="clinic-entry-top">
              <div>
                <span className="site-eyebrow">CLINIC LOCATION</span>
                <h2>{clinic.name}</h2>
                <p>
                  {clinic.address_line1}
                  {clinic.address_line2 ? `, ${clinic.address_line2}` : ""}
                </p>
                <p>
                  {clinic.city}, {clinic.province} {clinic.postal_code}
                </p>
                {clinic.phone && <p>{clinic.phone}</p>}
              </div>

              <button
                type="button"
                className="clinic-details-button"
                onClick={() => void viewDetails(clinic.id)}
                aria-expanded={selectedClinic === clinic.id}
              >
                {selectedClinic === clinic.id ? "Hide details" : "View details"}
              </button>
            </div>

            {selectedClinic === clinic.id && (
              <div className="clinic-details">
                {detailsLoading ? (
                  <p>Loading clinic information...</p>
                ) : knowledge ? (
                  (() => {
                    // only show fields the clinic has actually filled in
                    const entries = (
                      [
                        ["Opening hours", knowledge.hours_info],
                        ["Insurance", knowledge.insurance_info],
                        ["Parking", knowledge.parking_info],
                        ["Accessibility", knowledge.accessibility_info],
                        ["Appointment policy", knowledge.appointment_policy],
                        ["Additional information", knowledge.additional_info],
                      ] as const
                    ).filter(([, value]) => Boolean(value?.trim()));

                    if (entries.length === 0) {
                      return (
                        <p>
                          No additional information has been published for this
                          clinic yet.
                        </p>
                      );
                    }

                    return (
                      <dl>
                        {entries.map(([label, value]) => (
                          <div key={label}>
                            <dt>{label}</dt>
                            <dd>{value}</dd>
                          </div>
                        ))}
                      </dl>
                    );
                  })()
                ) : (
                  <p>Clinic information is unavailable.</p>
                )}
              </div>
            )}
          </article>
        ))}
      </div>

      <div className="site-section-heading">
        <h2>Appointment services</h2>
        <p>Services currently listed in our appointment catalog.</p>
      </div>

      <div className="clinic-services">
        {services.map((service) => (
          <div key={service.id} className="clinic-service">
            <h3>{service.name}</h3>
            {/* the portal shows the full description, not the one-line
                summary the assistant uses when listing services */}
            {(service.description ?? service.summary) && (
              <p>{service.description ?? service.summary}</p>
            )}
          </div>
        ))}
        {!loading && services.length === 0 && !error && (
          <p>No services are currently listed.</p>
        )}
      </div>

      <Link className="site-primary-link" to="/assistant">
        Find an appointment <span aria-hidden="true">→</span>
      </Link>
    </div>
  );
}
