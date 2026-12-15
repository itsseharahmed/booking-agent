"""Application configuration loaded from environment variables."""

import os
from pathlib import Path

from dotenv import load_dotenv

# resolve the repository root from this file's location.
PROJECT_ROOT = Path(__file__).resolve().parents[5]

# environment variables explicitly set by the operating system.
load_dotenv(PROJECT_ROOT / ".env")


# loads the database url record.
def get_database_url() -> str:
    """Return the configured PostgreSQL connection string."""
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise RuntimeError(
            "DATABASE_URL is not configured. "
            "Set it in the environment or root .env file."
        )

    return database_url


# loads the jwt secret key record.
def get_jwt_secret_key() -> str:
    secret = os.getenv("JWT_SECRET_KEY")

    if not secret:
        raise RuntimeError("JWT_SECRET_KEY is not configured")

    return secret


# decides whether refresh cookies are marked Secure.
def get_cookie_secure() -> bool:
    """Return False only when COOKIE_SECURE is explicitly disabled.

    Defaults to True so a missing variable in production cannot
    silently downgrade the refresh cookie to plain HTTP.
    """
    return os.getenv("COOKIE_SECURE", "true").strip().lower() != "false"


# decides the SameSite policy for refresh cookies.
def get_cookie_samesite() -> str:
    """Return the SameSite policy for the refresh cookie.

    "lax" is correct when the frontend and api share a site. A
    deployment that serves them from different sites must set
    COOKIE_SAMESITE=none, which browsers only honour together with
    Secure, or the browser will drop the cookie on every request.
    """
    value = os.getenv("COOKIE_SAMESITE", "lax").strip().lower()

    if value not in {"lax", "strict", "none"}:
        raise RuntimeError("COOKIE_SAMESITE must be one of: lax, strict, none")

    return value


# loads the public address the frontend is served from.
def get_app_base_url() -> str:
    """Return the base URL used to build links sent by email.

    A reset link has to point at the frontend, which the API cannot
    infer: the Host header is attacker-controlled, and trusting it is
    how password reset poisoning works.
    """
    base_url = os.getenv("APP_BASE_URL")

    if not base_url:
        raise RuntimeError(
            "APP_BASE_URL is not configured. Email links cannot be built without it."
        )

    return base_url.rstrip("/")


# loads the transactional email api key, if one is configured.
def get_resend_api_key() -> str | None:
    """Return the Resend API key, or None when email is not configured.

    A missing key is not an error. Development and the test suite run
    without one and fall back to logging the message, so the invite
    flow stays usable before a provider account exists.
    """
    return os.getenv("RESEND_API_KEY") or None


# which email provider sends mail: "smtp", "resend" or "log"; None when
# unset, which keeps the original rule (Resend if a key exists, else log)
def get_email_provider() -> str | None:
    return os.getenv("EMAIL_PROVIDER", "").strip().lower() or None


# the sender address if one is set, without failing when it is not
def get_configured_email_from_address() -> str | None:
    return os.getenv("EMAIL_FROM_ADDRESS", "").strip() or None


# the name shown beside the sender address, e.g. "Dr. Shaikh Optometry"
def get_email_from_name() -> str | None:
    return os.getenv("EMAIL_FROM_NAME", "").strip() or None


# the SMTP server; Gmail by default
def get_smtp_host() -> str:
    return os.getenv("SMTP_HOST", "").strip() or "smtp.gmail.com"


# 587 (STARTTLS) by default; 465 means TLS from the first byte
def get_smtp_port() -> int:
    raw = os.getenv("SMTP_PORT", "").strip() or "587"

    try:
        port = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"SMTP_PORT must be a number, not {raw!r}") from exc

    if not 0 < port < 65536:
        raise RuntimeError(f"SMTP_PORT is out of range: {port}")

    return port


def get_smtp_username() -> str | None:
    return os.getenv("SMTP_USERNAME", "").strip() or None


# for Gmail this is an app password, never the account password
def get_smtp_password() -> str | None:
    return os.getenv("SMTP_PASSWORD") or None


# loads the address outgoing email is sent from.
def get_email_from_address() -> str:
    address = os.getenv("EMAIL_FROM_ADDRESS")

    if not address:
        raise RuntimeError(
            "EMAIL_FROM_ADDRESS is not configured. "
            "Resend only accepts a sender on a verified domain."
        )

    return address


# loads the redis connection url
def get_redis_url() -> str:
    redis_url = os.getenv("REDIS_DEVELOPMENT_URL")

    if not redis_url:
        raise RuntimeError("REDIS_DEVELOPMENT_URL is not configured")

    return redis_url


# loads the dedicated redis test connection url
def get_test_redis_url() -> str:
    redis_url = os.getenv("REDIS_TESTING_URL")
    if not redis_url:
        raise RuntimeError("REDIS_TESTING_URL is not configured")
    return redis_url


# loads the groq api key
def get_groq_api_key() -> str:
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured")

    return api_key


# loads the configured groq model
def get_groq_model() -> str:
    return os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")


# loads the browser origins allowed to call the api directly
def get_cors_allowed_origins() -> list[str]:
    """Return the configured CORS origins.

    Empty by default: local development proxies the API through Vite, so
    cross-origin access must be opted into explicitly per environment.
    """
    raw = os.getenv("CORS_ALLOWED_ORIGINS", "")

    return [origin.strip() for origin in raw.split(",") if origin.strip()]


# whether this process sends appointment reminder emails on a timer
def get_reminders_enabled() -> bool:
    return os.getenv("REMINDERS_ENABLED", "").strip().lower() in {"1", "true", "yes"}


# how often the reminder check runs; at least a minute
def get_reminder_interval_seconds() -> int:
    raw = os.getenv("REMINDER_INTERVAL_SECONDS", "").strip() or "900"

    try:
        seconds = int(raw)
    except ValueError as exc:
        raise RuntimeError(
            f"REMINDER_INTERVAL_SECONDS must be a number, not {raw!r}"
        ) from exc

    if seconds < 60:
        raise RuntimeError("REMINDER_INTERVAL_SECONDS must be at least 60")

    return seconds
