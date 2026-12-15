import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import "../App.css";
import { useAuth } from "../auth/AuthContext";
import ChatMessage from "../components/ChatMessage";

type BookingProposal = {
  action: "book";
  clinic_id: number;
  optometrist_id: number;
  service_id: number;
  start_at: string;
  requires_confirmation: true;
};

type CancellationProposal = {
  action: "cancel";
  appointment_id: number;
  requires_confirmation: true;
};

type Proposal = BookingProposal | CancellationProposal;

type ChatResponse = {
  conversation_id: string;
  response: string;
  proposal: Proposal | null;
};

type PreparedConfirmation = {
  confirmation_token: string;
  action: "book" | "cancel";
  expires_in_seconds: number;
  details: Record<string, string | number>;
};

type ConversationMessage = {
  role: "patient" | "assistant";
  content: string;
};

type AuthenticatedFetch = (
  input: string,
  init?: RequestInit,
) => Promise<Response>;

async function apiRequest<T>(
  authenticatedFetch: AuthenticatedFetch,
  path: string,
  body?: unknown,
): Promise<T> {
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
    let message = `Request failed (${response.status})`;

    try {
      const data = (await response.json()) as { detail?: unknown };

      if (typeof data.detail === "string") {
        message = data.detail;
      }
    } catch {
      //keep the generic error
    }

    throw new Error(message);
  }

  return (await response.json()) as T;
}

function formatDetail(key: string, value: string | number): string {
  if (key === "start_at" || key === "end_at") {
    const date = new Date(String(value));

    if (!Number.isNaN(date.getTime())) {
      return new Intl.DateTimeFormat("en-CA", {
        dateStyle: "full",
        timeStyle: "short",
        timeZone: "America/Toronto",
      }).format(date);
    }
  }

  if (key === "appointment_price") {
    const price = Number(value);

    if (Number.isFinite(price)) {
      return new Intl.NumberFormat("en-CA", {
        style: "currency",
        currency: "CAD",
      }).format(price);
    }
  }

  return String(value);
}

// what the patient reviews before approving, in this order. The
// confirmation also carries ids, which identify the booking for the
// server and are never shown.
const DETAIL_LABELS: [key: string, label: string][] = [
  ["service_name", "Service"],
  ["clinic_name", "Clinic"],
  ["optometrist_name", "Optometrist"],
  ["start_at", "Date and time"],
  ["appointment_price", "Price"],
];

function reviewDetails(
  details: Record<string, string | number>,
): [label: string, value: string][] {
  return DETAIL_LABELS.filter(([key]) => details[key] !== undefined).map(
    ([key, label]) => [label, formatDetail(key, details[key])],
  );
}

// "Comprehensive Eye Exam at Lawrence Optical on Saturday, ..." from
// whichever names the server returned
function describeAppointment(data: Record<string, unknown>): string {
  const service =
    typeof data.service_name === "string" ? data.service_name : "";
  const clinic = typeof data.clinic_name === "string" ? data.clinic_name : "";
  const when =
    typeof data.start_at === "string"
      ? formatDetail("start_at", data.start_at)
      : "";

  return [service, clinic && `at ${clinic}`, when && `on ${when}`]
    .filter(Boolean)
    .join(" ");
}

function App() {
  const { token, authenticatedFetch } = useAuth();

  const [message, setMessage] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [prepared, setPrepared] = useState<PreparedConfirmation | null>(null);
  const [approved, setApproved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState("");

  const chatEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView?.({
      behavior: "smooth",
      block: "end",
    });
  }, [messages]);

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!message.trim() || !token || busy || prepared) {
      return;
    }

    const userMessage = message.trim();

    setBusy(true);
    setError("");
    setResult("");
    setProposal(null);
    setMessage("");

    setMessages((previous) => [
      ...previous,
      { role: "patient", content: userMessage },
    ]);

    try {
      const data = await apiRequest<ChatResponse>(
        authenticatedFetch,
        "/agent/chat",
        {
          message: userMessage,
          ...(conversationId ? { conversation_id: conversationId } : {}),
        },
      );

      setConversationId(data.conversation_id);

      setMessages((previous) => [
        ...previous,
        { role: "assistant", content: data.response },
      ]);

      setProposal(data.proposal);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Chat request failed");
    } finally {
      setBusy(false);
    }
  }

  async function prepareAction() {
    if (!proposal || !token || busy) {
      return;
    }

    setBusy(true);
    setError("");

    try {
      const data = await apiRequest<PreparedConfirmation>(
        authenticatedFetch,
        "/agent/confirmations/prepare",
        proposal,
      );

      setPrepared(data);
      setApproved(false);
      setProposal(null);
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Could not prepare confirmation",
      );
    } finally {
      setBusy(false);
    }
  }

  async function approveAction() {
    if (!prepared || !token || busy) {
      return;
    }

    setBusy(true);
    setError("");

    try {
      const data = await apiRequest<{ approved: boolean }>(
        authenticatedFetch,
        `/agent/confirmations/${encodeURIComponent(
          prepared.confirmation_token,
        )}/approve`,
      );

      if (!data.approved) {
        throw new Error("The confirmation was not approved.");
      }

      setApproved(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Approval failed");
    } finally {
      setBusy(false);
    }
  }

  async function executeAction() {
    if (!prepared || !approved || !token || busy) {
      return;
    }

    setBusy(true);
    setError("");

    try {
      const data = await apiRequest<Record<string, unknown>>(
        authenticatedFetch,
        `/agent/confirmations/${encodeURIComponent(
          prepared.confirmation_token,
        )}/execute/${prepared.action}`,
      );

      const appointmentId = data.appointment_id;

      if (
        (typeof appointmentId !== "number" &&
          typeof appointmentId !== "string") ||
        !appointmentId
      ) {
        throw new Error(
          "The server did not return an appointment ID. Check your appointments before booking again.",
        );
      }

      // the id proves the write happened; the patient hears names
      const appointment = describeAppointment(data);
      const booked = prepared.action === "book";

      setResult(
        booked
          ? "Your appointment is booked. You'll find it under My appointments."
          : "Your appointment is cancelled.",
      );

      setMessages((previous) => [
        ...previous,
        {
          role: "assistant",
          content: booked
            ? `**Booking completed.**${appointment ? ` ${appointment}.` : ""}`
            : `**Cancellation completed.**${appointment ? ` ${appointment}.` : ""}`,
        },
      ]);

      setPrepared(null);
      setApproved(false);
      setProposal(null);
      setConversationId(null);
    } catch {
      //a failed response does not prove the database write failed
      //do not automatically retry while idempotency is deferred
      setError(
        "The booking server did not confirm the result. " +
          "Check your appointments before attempting this action again.",
      );

      setPrepared(null);
      setApproved(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="booking-app">
      <header className="assistant-page-heading">
        <span className="site-eyebrow">APPOINTMENT ASSISTANT</span>

        <h1>Let's find the right appointment.</h1>

        <p>
          Tell us what you need. We'll guide you through scheduling and
          confirmation.
        </p>

        <p>
          Prefer to pick a time yourself?{" "}
          <Link to="/book">Book without the assistant</Link>.
        </p>
      </header>

      <section className="panel">
        <div
          className="assistant-conversation"
          aria-label="Appointment conversation"
          aria-live="polite"
          aria-relevant="additions"
        >
          {messages.length === 0 && (
            <div className="assistant-welcome">
              <span className="site-eyebrow">LET'S GET STARTED</span>

              <h2>How can I help with your eye care?</h2>

              <p>
                Ask me to find an available appointment, explore clinics, or
                help with an existing booking.
              </p>

              <p className="assistant-example">
                Try: "Show me available eye exams this week."
              </p>
            </div>
          )}

          {messages.map((item, index) => (
            <ChatMessage key={index} role={item.role} content={item.content} />
          ))}

          {busy && (
            <div className="assistant-working" role="status">
              Processing your request…
            </div>
          )}

          <div ref={chatEndRef} />
        </div>

        <form
          className="assistant-composer"
          onSubmit={(event) => void sendMessage(event)}
        >
          <label htmlFor="chat-message">Your message</label>

          <textarea
            id="chat-message"
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            placeholder="Ask about appointments, availability, or clinics..."
            rows={3}
            maxLength={2000}
            disabled={busy || Boolean(prepared)}
          />

          <div className="assistant-composer-footer">
            <span>
              {prepared
                ? "Review or dismiss the pending confirmation to continue."
                : "Appointments require your approval before booking."}
            </span>

            <button
              type="submit"
              disabled={busy || !token || !message.trim() || Boolean(prepared)}
            >
              {busy ? "Working..." : "Send message"}
            </button>
          </div>
        </form>
      </section>

      {proposal && (
        <section className="assistant-action-panel">
          <span className="site-eyebrow">NEXT STEP</span>

          <h2>
            {proposal.action === "book"
              ? "Review your appointment"
              : "Review your cancellation"}
          </h2>

          <p>
            {proposal.action === "book"
              ? "We found a proposed appointment. We'll verify the time and price before you confirm."
              : "We'll verify that this appointment belongs to you before you confirm the cancellation."}
          </p>

          <button
            type="button"
            onClick={() => void prepareAction()}
            disabled={busy}
          >
            Validate proposal
          </button>

          <button
            type="button"
            className="secondary"
            disabled={busy}
            onClick={() => setProposal(null)}
          >
            Dismiss
          </button>
        </section>
      )}

      {prepared && (
        <section className="assistant-action-panel">
          <span className="site-eyebrow">CONFIRMATION REQUIRED</span>

          <h2>
            {prepared.action === "book"
              ? "Confirm appointment details"
              : "Confirm cancellation details"}
          </h2>

          <p>
            <strong>Action:</strong>{" "}
            {prepared.action === "book"
              ? "Book appointment"
              : "Cancel appointment"}
          </p>

          <dl className="confirmation-details">
            {reviewDetails(prepared.details).map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>

          {prepared.action === "book" && (
            <p className="hint">
              Review the appointment date, provider, service, and price before
              approving.
            </p>
          )}

          <p className="hint">
            Confirmation expires after {prepared.expires_in_seconds} seconds.
          </p>

          {!approved ? (
            <button
              type="button"
              onClick={() => void approveAction()}
              disabled={busy}
            >
              Approve exact details
            </button>
          ) : (
            <button
              type="button"
              onClick={() => void executeAction()}
              disabled={busy}
            >
              {prepared.action === "book"
                ? "Confirm booking"
                : "Confirm cancellation"}
            </button>
          )}

          <button
            type="button"
            className="secondary"
            disabled={busy}
            onClick={() => {
              setPrepared(null);
              setApproved(false);
            }}
          >
            Dismiss
          </button>
        </section>
      )}

      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}

      {result && (
        <p role="status" className="success">
          {result}
        </p>
      )}
    </main>
  );
}

export default App;