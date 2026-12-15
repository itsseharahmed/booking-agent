import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import { patientApi, type AppointmentService } from "../api/patient";
import "./BookPage.css";

// Booking without the assistant: pick a service, see openings at every
// clinic for a week, pick a day, pick a time, confirm. Everything is
// rechecked by the server when the booking is made.

const TORONTO = "America/Toronto";
const WEEK = 7;

type SearchOption = {
  clinic_id: number;
  clinic_name: string;
  optometrist_id: number;
  optometrist_name: string;
  appointment_date: string;
  weekday: string;
  appointment_price: string;
  openings: number;
  first_time: string;
  last_time: string;
};

type SearchResult = {
  service_name: string;
  from_date: string;
  to_date: string;
  clinics_searched: string[];
  options: SearchOption[];
};

type Slot = { start: string; end: string };

type DayAvailability = {
  appointment_price: string;
  slots: Slot[];
};

// today's date at the clinics, as YYYY-MM-DD
function todayInToronto(): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: TORONTO,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

function addDays(isoDate: string, days: number): string {
  const day = new Date(`${isoDate}T00:00:00Z`);
  day.setUTCDate(day.getUTCDate() + days);

  return day.toISOString().slice(0, 10);
}

// a calendar date, read as a date and never shifted by a timezone
function formatDay(isoDate: string): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "UTC",
    weekday: "long",
    month: "long",
    day: "numeric",
  }).format(new Date(`${isoDate}T00:00:00Z`));
}

// "12:00 PM", the same form the server uses for first and last times
function formatTime(instant: string): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: TORONTO,
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(instant));
}

function formatDateTime(instant: string): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: TORONTO,
    dateStyle: "full",
    timeStyle: "short",
  }).format(new Date(instant));
}

function formatPrice(value: string): string {
  return new Intl.NumberFormat("en-CA", {
    style: "currency",
    currency: "CAD",
  }).format(Number(value));
}

// the server's reason, or a generic message when it gave none
async function readError(response: Response, fallback: string) {
  try {
    const data = (await response.json()) as { detail?: unknown };

    if (typeof data.detail === "string") return data.detail;
  } catch {
    // keep the fallback
  }

  return `${fallback} (${response.status}).`;
}

export default function BookPage() {
  const { authenticatedFetch } = useAuth();

  const today = todayInToronto();

  const [services, setServices] = useState<AppointmentService[]>([]);
  const [serviceId, setServiceId] = useState<number | null>(null);
  const [weekStart, setWeekStart] = useState(today);

  // each request is keyed by what it asked for, so a stale answer is
  // never shown, and "loading" means the answer for this key is not in
  const searchKey = serviceId === null ? null : `${serviceId}|${weekStart}`;
  const [searchState, setSearchState] = useState<{
    key: string;
    result: SearchResult | null;
  } | null>(null);
  const search =
    searchState !== null && searchState.key === searchKey
      ? searchState.result
      : null;
  const searching = searchKey !== null && searchState?.key !== searchKey;

  const [chosen, setChosen] = useState<SearchOption | null>(null);
  // bumped to load the chosen day's times again after a failed booking
  const [timesVersion, setTimesVersion] = useState(0);

  const timesKey =
    chosen === null || serviceId === null
      ? null
      : [
          serviceId,
          chosen.clinic_id,
          chosen.optometrist_id,
          chosen.appointment_date,
          timesVersion,
        ].join("|");
  const [dayState, setDayState] = useState<{
    key: string;
    result: DayAvailability | null;
  } | null>(null);
  const day =
    dayState !== null && dayState.key === timesKey ? dayState.result : null;
  const loadingTimes = timesKey !== null && dayState?.key !== timesKey;

  const [slot, setSlot] = useState<Slot | null>(null);
  const [booking, setBooking] = useState(false);
  const [booked, setBooked] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    patientApi
      .services(authenticatedFetch)
      .then((list) => {
        if (active) setServices(list);
      })
      .catch((cause: unknown) => {
        if (active) {
          setError(
            cause instanceof Error ? cause.message : "Unable to load services.",
          );
        }
      });

    return () => {
      active = false;
    };
  }, [authenticatedFetch]);

  // openings at every clinic for the chosen service and week
  useEffect(() => {
    if (searchKey === null || serviceId === null) return;

    let active = true;

    const params = new URLSearchParams({
      service_id: String(serviceId),
      start_date: weekStart,
      days: String(WEEK),
    });

    authenticatedFetch(`/availability/search?${params.toString()}`)
      .then(async (response) => {
        if (!response.ok) {
          throw new Error(await readError(response, "Unable to find openings"));
        }

        return (await response.json()) as SearchResult;
      })
      .then((result) => {
        if (active) setSearchState({ key: searchKey, result });
      })
      .catch((cause: unknown) => {
        if (active) {
          setSearchState({ key: searchKey, result: null });
          setError(
            cause instanceof Error ? cause.message : "Unable to find openings.",
          );
        }
      });

    return () => {
      active = false;
    };
  }, [authenticatedFetch, searchKey, serviceId, weekStart]);

  // the exact times for the chosen clinic and day
  useEffect(() => {
    if (timesKey === null || chosen === null || serviceId === null) return;

    let active = true;

    const params = new URLSearchParams({
      clinic_id: String(chosen.clinic_id),
      optometrist_id: String(chosen.optometrist_id),
      service_id: String(serviceId),
      appointment_date: chosen.appointment_date,
    });

    authenticatedFetch(`/availability?${params.toString()}`)
      .then(async (response) => {
        if (!response.ok) {
          throw new Error(await readError(response, "Unable to load times"));
        }

        return (await response.json()) as DayAvailability;
      })
      .then((result) => {
        if (active) setDayState({ key: timesKey, result });
      })
      .catch((cause: unknown) => {
        if (active) {
          setDayState({ key: timesKey, result: null });
          setError(
            cause instanceof Error ? cause.message : "Unable to load times.",
          );
        }
      });

    return () => {
      active = false;
    };
  }, [authenticatedFetch, timesKey, chosen, serviceId]);

  // a new service or week starts the choice over
  function changeSearch(nextService: number | null, nextWeek: string) {
    setServiceId(nextService);
    setWeekStart(nextWeek);
    setChosen(null);
    setSlot(null);
    setError("");
  }

  function chooseDay(option: SearchOption) {
    setChosen(option);
    setSlot(null);
    setError("");
  }

  const service = services.find((item) => item.id === serviceId);

  async function book() {
    if (!chosen || !slot || !day || serviceId === null || booking) return;

    setBooking(true);
    setError("");

    try {
      const response = await authenticatedFetch("/appointments", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          clinic_id: chosen.clinic_id,
          optometrist_id: chosen.optometrist_id,
          service_id: serviceId,
          start_at: slot.start,
          // the server refuses the booking if this is no longer the price
          expected_price: day.appointment_price,
        }),
      });

      if (!response.ok) {
        setError(await readError(response, "Unable to book"));
        // the time may have gone or the price changed: show fresh times
        setSlot(null);
        setTimesVersion((version) => version + 1);
        return;
      }

      setBooked(
        `${service?.name ?? "Your appointment"} at ${chosen.clinic_name} ` +
          `with ${chosen.optometrist_name}, ${formatDateTime(slot.start)}.`,
      );
    } catch {
      // a lost response does not prove the booking failed
      setError(
        "We couldn't confirm the booking. Check My appointments before " +
          "trying again.",
      );
    } finally {
      setBooking(false);
    }
  }

  function startOver() {
    setBooked("");
    changeSearch(null, today);
  }

  if (booked) {
    return (
      <div className="site-page book-page">
        <section className="book-done" role="status">
          <span className="site-eyebrow">BOOKED</span>
          <h1>Your appointment is booked.</h1>
          <p>{booked}</p>

          <div className="book-actions">
            <Link className="site-primary-link" to="/appointments">
              View my appointments
            </Link>
            <button
              type="button"
              className="book-secondary"
              onClick={startOver}
            >
              Book another
            </button>
          </div>
        </section>
      </div>
    );
  }

  const groups = (search?.clinics_searched ?? []).map((name) => ({
    name,
    options: (search?.options ?? []).filter(
      (option) => option.clinic_name === name,
    ),
  }));

  return (
    <div className="site-page book-page">
      <div className="site-page-heading">
        <span className="site-eyebrow">BOOK A VISIT</span>
        <h1>Book an appointment</h1>
        <p>
          Choose a service to see openings at every clinic. Prefer to talk it
          through? <Link to="/assistant">Use the booking assistant</Link>.
        </p>
      </div>

      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}

      <section className="book-step">
        <h2>1. Service</h2>

        <label htmlFor="book-service">Service</label>
        <select
          id="book-service"
          value={serviceId ?? ""}
          onChange={(event) =>
            changeSearch(
              event.target.value ? Number(event.target.value) : null,
              today,
            )
          }
        >
          <option value="">Choose a service</option>
          {services.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </select>

        {service?.summary && <p className="hint">{service.summary}</p>}
      </section>

      {serviceId !== null && (
        <section className="book-step">
          <div className="book-week">
            <h2>2. Clinic and day</h2>

            <div className="book-week-controls">
              <button
                type="button"
                className="book-secondary"
                disabled={searching || weekStart <= today}
                onClick={() =>
                  changeSearch(serviceId, addDays(weekStart, -WEEK))
                }
              >
                Previous week
              </button>
              <button
                type="button"
                className="book-secondary"
                disabled={searching}
                onClick={() =>
                  changeSearch(serviceId, addDays(weekStart, WEEK))
                }
              >
                Next week
              </button>
            </div>
          </div>

          {searching && <p role="status">Finding openings…</p>}

          {search && (
            <>
              <p className="hint">
                {formatDay(search.from_date)} to {formatDay(search.to_date)}
              </p>

              {groups.length === 0 && <p>No clinics are taking bookings.</p>}

              {groups.map((group) => (
                <div key={group.name} className="book-clinic">
                  <h3>{group.name}</h3>

                  {group.options.length === 0 ? (
                    <p className="hint">No openings this week.</p>
                  ) : (
                    <div className="book-choices">
                      {group.options.map((option) => {
                        const selected =
                          chosen?.clinic_id === option.clinic_id &&
                          chosen.optometrist_id === option.optometrist_id &&
                          chosen.appointment_date === option.appointment_date;

                        return (
                          <button
                            key={`${option.optometrist_id}-${option.appointment_date}`}
                            type="button"
                            className="book-choice"
                            aria-pressed={selected}
                            onClick={() => chooseDay(option)}
                          >
                            <strong>
                              {formatDay(option.appointment_date)}
                            </strong>
                            <span>
                              {option.optometrist_name} · {option.openings}{" "}
                              {option.openings === 1 ? "opening" : "openings"},{" "}
                              {option.first_time} to {option.last_time}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              ))}
            </>
          )}
        </section>
      )}

      {chosen && (
        <section className="book-step">
          <h2>3. Time</h2>

          {loadingTimes && <p role="status">Loading times…</p>}

          {day && day.slots.length === 0 && (
            <p>That day has just filled up. Please choose another day.</p>
          )}

          {day && day.slots.length > 0 && (
            <div className="book-times">
              {day.slots.map((item) => (
                <button
                  key={item.start}
                  type="button"
                  className="book-time"
                  aria-pressed={slot?.start === item.start}
                  onClick={() => setSlot(item)}
                >
                  {formatTime(item.start)}
                </button>
              ))}
            </div>
          )}
        </section>
      )}

      {chosen && slot && day && (
        <section className="book-step book-review">
          <h2>4. Review and book</h2>

          <dl className="appointment-info">
            <div>
              <dt>Service</dt>
              <dd>{service?.name}</dd>
            </div>
            <div>
              <dt>Clinic</dt>
              <dd>{chosen.clinic_name}</dd>
            </div>
            <div>
              <dt>Optometrist</dt>
              <dd>{chosen.optometrist_name}</dd>
            </div>
            <div>
              <dt>Date and time</dt>
              <dd>{formatDateTime(slot.start)}</dd>
            </div>
            <div>
              <dt>Price</dt>
              <dd>{formatPrice(day.appointment_price)}</dd>
            </div>
          </dl>

          <button
            type="button"
            className="book-confirm"
            disabled={booking}
            onClick={() => void book()}
          >
            {booking ? "Booking…" : "Book appointment"}
          </button>
        </section>
      )}
    </div>
  );
}