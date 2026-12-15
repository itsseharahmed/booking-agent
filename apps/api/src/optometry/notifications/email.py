"""Transactional email.

One seam with the provider behind it. Callers only ever see
EmailSender, so switching between SMTP (Gmail today) and Resend is a
change to EMAIL_PROVIDER and nothing else.

Delivery failures are raised, not swallowed, because the right reaction
depends on the message. An admin invite that was never delivered is a
dead end and the caller has to say so; a booking notification that
failed must not undo the booking, so that caller logs and carries on.
"""

import logging
import smtplib
import ssl
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from email.message import EmailMessage as MimeMessage
from email.utils import formataddr
from functools import lru_cache
from typing import Protocol, runtime_checkable

import httpx

from optometry.core.config import (
    get_configured_email_from_address,
    get_email_from_address,
    get_email_from_name,
    get_email_provider,
    get_resend_api_key,
    get_smtp_host,
    get_smtp_password,
    get_smtp_port,
    get_smtp_username,
)

logger = logging.getLogger(__name__)

RESEND_ENDPOINT = "https://api.resend.com/emails"
REQUEST_TIMEOUT_SECONDS = 10.0

PROVIDER_SMTP = "smtp"
PROVIDER_RESEND = "resend"
PROVIDER_LOG = "log"

# the port where TLS starts immediately instead of through STARTTLS
SMTP_SSL_PORT = 465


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


class SmtpEmailSender:
    """Sends through an SMTP server, which today is Gmail.

    Gmail needs an app password (2-Step Verification on, then an app
    password generated for this app); the account password is refused.
    An app password stops working the moment the account password is
    changed, which shows up here as an authentication failure.
    """

    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        from_address: str,
        from_name: str | None = None,
        # injected so the tests never open a real connection
        smtp_factory: Callable[..., smtplib.SMTP] = smtplib.SMTP,
        smtp_ssl_factory: Callable[..., smtplib.SMTP] = smtplib.SMTP_SSL,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._from_address = from_address
        self._from_name = from_name
        self._smtp_factory = smtp_factory
        self._smtp_ssl_factory = smtp_ssl_factory

    # connects, logs in and hands over one message
    def send(self, message: EmailMessage) -> None:
        try:
            mime = self._build(message)
        except ValueError as exc:
            # a header with a line break in it; refusing it is what stops
            # anyone smuggling extra headers or recipients into a message
            raise EmailDeliveryError(f"Email could not be built: {exc}") from exc

        context = ssl.create_default_context()

        try:
            if self._port == SMTP_SSL_PORT:
                with self._smtp_ssl_factory(
                    self._host,
                    self._port,
                    timeout=REQUEST_TIMEOUT_SECONDS,
                    context=context,
                ) as smtp:
                    self._deliver(smtp, mime)
            else:
                with self._smtp_factory(
                    self._host,
                    self._port,
                    timeout=REQUEST_TIMEOUT_SECONDS,
                ) as smtp:
                    # never log in over an unencrypted connection
                    smtp.starttls(context=context)
                    self._deliver(smtp, mime)

        except smtplib.SMTPAuthenticationError as exc:
            # the usual cause is a changed account password, which
            # revokes every Gmail app password
            raise EmailDeliveryError(
                f"The email server refused the login ({exc.smtp_code}); "
                "check SMTP_USERNAME and the app password"
            ) from exc

        except (smtplib.SMTPException, OSError) as exc:
            # OSError covers refused connections, DNS failures and
            # timeouts; callers catch one exception type, not smtplib's
            raise EmailDeliveryError(f"Could not send through SMTP: {exc}") from exc

    def _build(self, message: EmailMessage) -> MimeMessage:
        mime = MimeMessage()
        mime["From"] = (
            formataddr((self._from_name, self._from_address))
            if self._from_name
            else self._from_address
        )
        mime["To"] = message.to
        mime["Subject"] = message.subject
        mime.set_content(message.body)

        return mime

    def _deliver(self, smtp: smtplib.SMTP, mime: MimeMessage) -> None:
        smtp.login(self._username, self._password)
        smtp.send_message(mime)


def _smtp_sender() -> SmtpEmailSender:
    username = get_smtp_username()
    password = get_smtp_password()

    if not username or not password:
        raise RuntimeError(
            "EMAIL_PROVIDER is smtp but SMTP_USERNAME or SMTP_PASSWORD is "
            "not configured."
        )

    return SmtpEmailSender(
        host=get_smtp_host(),
        port=get_smtp_port(),
        username=username,
        password=password,
        # Gmail sends as the signed-in account anyway, so that is the
        # natural default; another address needs a Gmail "send as" alias
        from_address=get_configured_email_from_address() or username,
        from_name=get_email_from_name(),
    )


def _resend_sender(api_key: str) -> ResendEmailSender:
    return ResendEmailSender(
        api_key=api_key,
        from_address=get_email_from_address(),
    )


# builds the sender this deployment is configured for
def create_email_sender() -> EmailSender:
    provider = get_email_provider()

    if provider == PROVIDER_SMTP:
        return _smtp_sender()

    if provider == PROVIDER_RESEND:
        api_key = get_resend_api_key()

        # an explicit choice that cannot work is an error, not a quiet
        # fall back to the log, which would drop every email in production
        if not api_key:
            raise RuntimeError(
                "EMAIL_PROVIDER is resend but RESEND_API_KEY is not set."
            )

        return _resend_sender(api_key)

    if provider == PROVIDER_LOG:
        return LoggingEmailSender()

    if provider is not None:
        raise RuntimeError(
            f"Unknown EMAIL_PROVIDER {provider!r}; use smtp, resend or log."
        )

    # unset: the original rule, so existing setups keep working
    api_key = get_resend_api_key()

    if not api_key:
        # development and tests run here, so a missing key is not an
        # error: it degrades to the log rather than failing a request
        return LoggingEmailSender()

    return _resend_sender(api_key)


# provides one shared sender per process
@lru_cache(maxsize=1)
def get_email_sender() -> EmailSender:
    return create_email_sender()
