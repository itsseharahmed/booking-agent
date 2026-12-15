import ReactMarkdown from "react-markdown";
import { Link } from "react-router-dom";
import remarkGfm from "remark-gfm";

type ChatMessageProps = {
  role: "patient" | "assistant";
  content: string;
};

// "/appointments", but not "//other-site.com"
function isAppPath(href: string | undefined): href is string {
  return href !== undefined && href.startsWith("/") && !href.startsWith("//");
}

export default function ChatMessage({ role, content }: ChatMessageProps) {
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
                a: ({ children, href, ...props }) =>
                  // a page of this app, such as My appointments, opens in
                  // the same tab without reloading; anything else opens in
                  // a new tab
                  isAppPath(href) ? (
                    <Link to={href}>{children}</Link>
                  ) : (
                    <a
                      {...props}
                      href={href}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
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