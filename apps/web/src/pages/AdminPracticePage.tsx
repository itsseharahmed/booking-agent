import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAdminAuth } from "../auth/AdminAuthContext";
import "./AdminKnowledgePage.css";

type PracticeTopic = {
  topic: string;
  title: string;
  content: string;
};

const TOPIC_PATTERN = /^[a-z][a-z0-9_]{1,63}$/;

export default function AdminPracticePage() {
  const { adminFetch } = useAdminAuth();

  const [topics, setTopics] = useState<PracticeTopic[]>([]);
  const [newTopic, setNewTopic] = useState<PracticeTopic>({
    topic: "",
    title: "",
    content: "",
  });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadTopics = useCallback(async () => {
    const response = await adminFetch("/admin/practice-knowledge");

    if (!response.ok) {
      throw new Error("Unable to load practice information.");
    }

    setTopics((await response.json()) as PracticeTopic[]);
  }, [adminFetch]);

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        await loadTopics();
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
  }, [loadTopics]);

  async function saveTopic(topic: PracticeTopic) {
    if (busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(
        `/admin/practice-knowledge/${topic.topic}`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title: topic.title.trim(),
            content: topic.content.trim(),
          }),
        },
      );

      if (!response.ok) {
        throw new Error(`Unable to save (${response.status}).`);
      }

      await loadTopics();
      setNotice(`Saved "${topic.title.trim()}".`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save.");
    } finally {
      setBusy(false);
    }
  }

  async function removeTopic(topic: string) {
    if (busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const response = await adminFetch(`/admin/practice-knowledge/${topic}`, {
        method: "DELETE",
      });

      if (!response.ok) {
        throw new Error(`Unable to remove topic (${response.status}).`);
      }

      await loadTopics();
      setNotice("Topic removed.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to remove.");
    } finally {
      setBusy(false);
    }
  }

  async function addTopic(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const slug = newTopic.topic.trim().toLowerCase();

    if (!TOPIC_PATTERN.test(slug)) {
      setError(
        "Use a lowercase identifier of at least two characters, " +
          "letters, numbers and underscores only.",
      );
      return;
    }

    await saveTopic({ ...newTopic, topic: slug });
    setNewTopic({ topic: "", title: "", content: "" });
  }

  return (
    <main className="admin-page">
      <header className="admin-header">
        <div>
          <span className="site-eyebrow">PRACTICE-WIDE</span>
          <h1>Practice information</h1>
          <p>
            These answers are used for every clinic. Editing them changes what
            the assistant tells all patients.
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
        <p role="status">Loading practice information...</p>
      ) : (
        <section className="admin-editor">
          {topics.length === 0 && <p>No practice-wide topics yet.</p>}

          {topics.map((topic) => (
            <div className="admin-field" key={topic.topic}>
              <label htmlFor={`title-${topic.topic}`}>{topic.topic}</label>
              <input
                id={`title-${topic.topic}`}
                type="text"
                maxLength={120}
                disabled={busy}
                value={topic.title}
                onChange={(event) =>
                  setTopics((current) =>
                    current.map((item) =>
                      item.topic === topic.topic
                        ? { ...item, title: event.target.value }
                        : item,
                    ),
                  )
                }
              />
              <textarea
                aria-label={`${topic.topic} content`}
                rows={3}
                maxLength={4000}
                disabled={busy}
                value={topic.content}
                onChange={(event) =>
                  setTopics((current) =>
                    current.map((item) =>
                      item.topic === topic.topic
                        ? { ...item, content: event.target.value }
                        : item,
                    ),
                  )
                }
              />
              <div className="admin-topic-actions">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void saveTopic(topic)}
                >
                  Save
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void removeTopic(topic.topic)}
                >
                  Remove
                </button>
              </div>
            </div>
          ))}

          <h2>Add a topic</h2>

          <form onSubmit={(event) => void addTopic(event)}>
            <div className="admin-field">
              <label htmlFor="new-topic">Identifier</label>
              <input
                id="new-topic"
                type="text"
                maxLength={64}
                disabled={busy}
                value={newTopic.topic}
                onChange={(event) =>
                  setNewTopic((current) => ({
                    ...current,
                    topic: event.target.value,
                  }))
                }
              />

              <label htmlFor="new-title">Title</label>
              <input
                id="new-title"
                type="text"
                maxLength={120}
                disabled={busy}
                value={newTopic.title}
                onChange={(event) =>
                  setNewTopic((current) => ({
                    ...current,
                    title: event.target.value,
                  }))
                }
              />

              <label htmlFor="new-content">Content</label>
              <textarea
                id="new-content"
                rows={3}
                maxLength={4000}
                disabled={busy}
                value={newTopic.content}
                onChange={(event) =>
                  setNewTopic((current) => ({
                    ...current,
                    content: event.target.value,
                  }))
                }
              />
            </div>

            <button className="admin-save" type="submit" disabled={busy}>
              {busy ? "Working..." : "Add topic"}
            </button>
          </form>
        </section>
      )}
    </main>
  );
}
