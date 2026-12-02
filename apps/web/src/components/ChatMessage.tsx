import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

type ChatMessageProps = {
  role: "patient" | "assistant";
  content: string;
};

export default function ChatMessage({
  role,
  content,
}: ChatMessageProps) {
  const isAssistant = role === "assistant";

  return (
    <article
      className={`assistant-message ${
        isAssistant ? "from-assistant" : "from-patient"
      }`}
    >
      {isAssistant && (
        <div className="assistant-avatar" aria-hidden="true">
          O
        </div>
      )}

      <div className="assistant-message-body">
        <span className="assistant-message-author">
          {isAssistant ? "Booking assistant" : "You"}
        </span>

        <div className="assistant-message-content">
          {isAssistant ? (
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              skipHtml
              components={{
                a: ({ children, ...props }) => (
                  <a {...props} target="_blank" rel="noopener noreferrer">
                    {children}
                  </a>
                ),
              }}
            >
              {content}
            </ReactMarkdown>
          ) : (
            <p>{content}</p>
          )}
        </div>
      </div>
    </article>
  );
}