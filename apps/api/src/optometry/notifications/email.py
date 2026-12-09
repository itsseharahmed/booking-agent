"""Transactional email.

One seam with the provider behind it. Swapping Resend for Postmark or
SES means adding a sender class here and nothing else, because callers
only ever see EmailSender.

Delivery failures are raised, not swallowed, because the right reaction
depends on the message. An admin invite that was never delivered is a
dead end and the caller has to say so; a booking notification that
failed must not undo the booking, so that caller logs and carries on.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol, runtime_checkable

import httpx

from optometry.core.config import get_email_from_address, get_resend_api_key

logger = logging.getLogger(__name__)

RESEND_ENDPOINT = "https://api.resend.com/emails"
REQUEST_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class EmailMessage:
    """A single plain-text email.

    Plain text only, deliberately. Every message this app sends is
    short and transactional, and HTML would add a template layer plus
    a second body to keep in step for no benefit a patient would
    notice.
    """

    to: str
    subject: str
    body: str


class EmailDeliveryError(RuntimeError):
    """Raised when the provider did not accept the message."""


@runtime_checkable
class EmailSender(Protocol):
    # hands the message to whatever actually delivers it
    def send(self, message: EmailMessage) -> None: ...


class LoggingEmailSender:
    """Writes the message to the log instead of sending it.

    This is what runs in development when no API key is configured. It
    prints the body in full so an invite link can be copied out of the
    log, which is the whole point: the invite flow stays usable without
    a provider account.
    """

    # records the message that would have been sent
    def send(self, message: EmailMessage) -> None:
        # warning, not info: an email that should have gone out did not,
        # which is worth seeing in any environment where this sender is
        # active, and info is invisible at the default log level
        logger.warning(
            "Email not sent (no provider configured)\nTo: %s\nSubject: %s\n\n%s",
            message.to,
            message.subject,
            message.body,
        )


class ResendEmailSender:
    """Sends through Resend's HTTP API."""

    def __init__(
        self,
        *,
        api_key: str,
        from_address: str,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._from_address = from_address
        # an injected client is how the tests avoid real network calls
        self._client = client

    # posts the message to the provider
    def send(self, message: EmailMessage) -> None:
        payload: Mapping[str, object] = {
            "from": self._from_address,
            "to": [message.to],
            "subject": message.subject,
            "text": message.body,
        }

        try:
            if self._client is None:
                with httpx.Client(timeout=REQUEST_TIMEOUT_SECONDS) as client:
                    response = self._post(client, payload)
            else:
                response = self._post(self._client, payload)

        except httpx.HTTPError as exc:
            raise EmailDeliveryError(
                f"Could not reach the email provider: {exc}"
            ) from exc

        if response.status_code >= 400:
            # the body carries the provider's reason, which is the only
            # useful thing in the log when a send starts failing
            raise EmailDeliveryError(
                f"Email provider rejected the message ({response.status_code}): "
                f"{response.text[:200]}"
            )

    def _post(
        self, client: httpx.Client, payload: Mapping[str, object]
    ) -> httpx.Response:
        return client.post(
            RESEND_ENDPOINT,
            json=payload,
            headers={"Authorization": f"Bearer {self._api_key}"},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )


# builds the sender this deployment is configured for
def create_email_sender() -> EmailSender:
    api_key = get_resend_api_key()

    if not api_key:
        # development and tests run here, so a missing key is not an
        # error: it degrades to the log rather than failing a request
        return LoggingEmailSender()

    return ResendEmailSender(
        api_key=api_key,
        from_address=get_email_from_address(),
    )


# provides one shared sender per process
@lru_cache(maxsize=1)
def get_email_sender() -> EmailSender:
    return create_email_sender()
