"""Settings applied to every test.

The real .env is loaded when the app is imported, and once Gmail is set
up there, it would send real email. Every test therefore runs with email
going to the log and the reminder timer off, whatever .env says. Tests
that check provider selection clear these themselves.
"""

from collections.abc import Iterator

import pytest

from optometry.notifications.email import get_email_sender


@pytest.fixture(autouse=True)
def never_send_real_email(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("EMAIL_PROVIDER", "log")
    monkeypatch.setenv("REMINDERS_ENABLED", "false")

    # the sender is built once per process; rebuild it under these settings
    get_email_sender.cache_clear()
    yield
    get_email_sender.cache_clear()
