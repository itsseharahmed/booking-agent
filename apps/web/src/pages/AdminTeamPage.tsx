import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAdminAuth } from "../auth/AdminAuthContext";
import "./AdminKnowledgePage.css";
import "./AdminTeamPage.css";

type Clinic = {
  id: number;
  name: string;
  is_active: boolean;
};

type Invite = {
  id: number;
  email: string;
  clinic_ids: number[];
  expires_at: string;
  created_at: string;
};

type CreatedInvite = Invite & { email_sent: boolean };

// reads FastAPI's error detail, which may be a string or a list
async function errorDetail(response: Response, fallback: string) {
  try {
    const data = (await response.json()) as { detail?: unknown };

    if (typeof data.detail === "string") return data.detail;
  } catch {
    // the body was not JSON; the fallback says enough
  }

  return fallback;
}

function formatDate(value: string): string {
  return new Date(value).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export default function AdminTeamPage() {
  const { adminFetch } = useAdminAuth();

  const [clinics, setClinics] = useState<Clinic[]>([]);
  const [invites, setInvites] = useState<Invite[]>([]);
  const [email, setEmail] = useState("");
  const [selected, setSelected] = useState<number[]>([]);
  // the invite awaiting a second click before it is revoked
  const [confirmingId, setConfirmingId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [forbidden, setForbidden] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadInvites = useCallback(async () => {
    const response = await adminFetch("/admin/invites");

    if (response.status === 403) {
      setForbidden(true);
      return;
    }

    if (!response.ok) {
      throw new Error("Unable to load invitations.");
    }

    setInvites((await response.json()) as Invite[]);
  }, [adminFetch]);

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        const response = await adminFetch("/clinics");

        if (!response.ok) {
          throw new Error("Unable to load clinics.");
        }

        const data = (await response.json()) as Clinic[];

        if (active) setClinics(data);

        await loadInvites();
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
  }, [adminFetch, loadInvites]);

  function clinicNames(ids: number[]): string {
    return (
      ids
        // a clinic missing from the list has been removed; never show its id
        .map(
          (id) =>
            clinics.find((clinic) => clinic.id === id)?.name ??
            "Removed clinic",
        )
        .join(", ")
    );
  }

  function toggleClinic(id: number, checked: boolean) {
    setSelected((current) =>
      checked ? [...current, id] : current.filter((value) => value !== id),
    );
  }

  async function sendInvite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (busy) return;

    if (selected.length === 0) {
      setError("Choose at least one clinic for this person to manage.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch("/admin/invites", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), clinic_ids: selected }),
      });

      if (!response.ok) {
        throw new Error(
          await errorDetail(
            response,
            `Unable to send the invitation (${response.status}).`,
          ),
        );
      }

      const created = (await response.json()) as CreatedInvite;

      // the invitation exists either way; the owner needs to know
      // whether to chase the email or resend
      setNotice(
        created.email_sent
          ? `Invitation sent to ${created.email}.`
          : `Invitation created for ${created.email}, but the email could not be sent. Send it again to retry.`,
      );
      setEmail("");
      setSelected([]);
      await loadInvites();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to invite.");
    } finally {
      setBusy(false);
    }
  }

  async function revoke(invite: Invite) {
    if (busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(`/admin/invites/${invite.id}`, {
        method: "DELETE",
      });

      // 404 means it was already used, expired or revoked: refreshing the
      // list is the right outcome either way
      if (!response.ok && response.status !== 404) {
        throw new Error(
          `Unable to revoke the invitation (${response.status}).`,
        );
      }

      setNotice(`Invitation for ${invite.email} withdrawn.`);
      setConfirmingId(null);
      await loadInvites();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to revoke.");
    } finally {
      setBusy(false);
    }
  }

  if (forbidden) {
    return (
      <main className="admin-page">
        <header className="admin-header">
          <div>
            <span className="site-eyebrow">TEAM</span>
            <h1>Team</h1>
            <p>Only the practice owner can invite administrators.</p>
          </div>
        </header>
      </main>
    );
  }

  return (
    <main className="admin-page">
      <header className="admin-header">
        <div>
          <span className="site-eyebrow">TEAM</span>
          <h1>Team</h1>
          <p>
            Invite staff to manage specific clinics. They choose their own
            password from the link, which works once and expires in 7 days.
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
        <p role="status">Loading team...</p>
      ) : (
        <section className="admin-editor">
          <h2>Invite an administrator</h2>

          <form onSubmit={(event) => void sendInvite(event)}>
            <div className="admin-field">
              <label htmlFor="invite-email">Email address</label>
              <input
                id="invite-email"
                type="email"
                required
                maxLength={254}
                disabled={busy}
                value={email}
                onChange={(event) => setEmail(event.target.value)}
              />
            </div>

            <div className="admin-field">
              <fieldset className="team-clinics" disabled={busy}>
                <legend>Clinics they can manage</legend>

                {clinics.map((clinic) => (
                  <label key={clinic.id}>
                    <input
                      type="checkbox"
                      checked={selected.includes(clinic.id)}
                      onChange={(event) =>
                        toggleClinic(clinic.id, event.target.checked)
                      }
                    />
                    {clinic.name}
                    {!clinic.is_active && " (inactive)"}
                  </label>
                ))}
              </fieldset>
            </div>

            <button className="admin-save" type="submit" disabled={busy}>
              {busy ? "Working..." : "Send invitation"}
            </button>
          </form>

          <h2>Pending invitations</h2>

          {invites.length === 0 ? (
            <p>No pending invitations.</p>
          ) : (
            <ul className="team-invites">
              {invites.map((invite) => (
                <li key={invite.id}>
                  <div>
                    <strong>{invite.email}</strong>
                    <span>
                      {clinicNames(invite.clinic_ids)} · expires{" "}
                      {formatDate(invite.expires_at)}
                    </span>
                  </div>

                  <div className="admin-topic-actions">
                    {confirmingId === invite.id ? (
                      <>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void revoke(invite)}
                        >
                          Confirm withdraw
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => setConfirmingId(null)}
                        >
                          Keep
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        disabled={busy}
                        aria-label={`Withdraw invitation for ${invite.email}`}
                        onClick={() => setConfirmingId(invite.id)}
                      >
                        Withdraw
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </main>
  );
}