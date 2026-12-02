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
