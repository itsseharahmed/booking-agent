// what the server says happened to the patient's email after a booking
// or cancellation made by staff
export type EmailStatus = "sent" | "failed" | "no_email";

const NOTES: Record<"booking" | "cancellation", Record<EmailStatus, string>> = {
  booking: {
    sent: "A confirmation was emailed to the patient.",
    failed:
      "The confirmation email could not be sent. Give the patient the details now.",
    no_email: "No email on file. Give the patient the details now.",
  },
  cancellation: {
    sent: "The patient was emailed.",
    failed: "The cancellation email could not be sent. Let the patient know.",
    no_email: "No email on file. Let the patient know.",
  },
};

// one sentence for the front desk, or "" when the server did not say
export function emailNote(
  kind: "booking" | "cancellation",
  status: unknown,
): string {
  return typeof status === "string" && status in NOTES[kind]
    ? NOTES[kind][status as EmailStatus]
    : "";
}

// reads email_status from a response body without ever failing the action
export async function readEmailStatus(response: Response): Promise<unknown> {
  try {
    const data = (await response.json()) as { email_status?: unknown };

    return data.email_status;
  } catch {
    return undefined;
  }
}