"""The email seam: provider selection, payload shape and failure modes."""

import logging

import httpx
import pytest

from optometry.notifications.email import (
    RESEND_ENDPOINT,
    EmailDeliveryError,
    EmailMessage,
    EmailSender,
    LoggingEmailSender,
    ResendEmailSender,
    create_email_sender,
)
from tests.support import FailingEmailSender, RecordingEmailSender

MESSAGE = EmailMessage(
    to="front-desk@example.com",
    subject="You have been invited",
    body="Open https://example.com/admin/invite/abc123 to set your password.",
)


def transport(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


# these tests cover the rule used when EMAIL_PROVIDER is unset; a value in
# the developer's .env (e.g. smtp) must not leak in and change the answer
@pytest.fixture(autouse=True)
def no_provider_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EMAIL_PROVIDER", raising=False)


# checks the doubles satisfy the protocol the app depends on
@pytest.mark.parametrize(
    "sender",
    [LoggingEmailSender(), RecordingEmailSender(), FailingEmailSender()],
)
def test_senders_satisfy_the_protocol(sender: object) -> None:
    assert isinstance(sender, EmailSender)


# checks a missing api key degrades to logging rather than failing
def test_no_api_key_falls_back_to_logging(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("RESEND_API_KEY", raising=False)

    assert isinstance(create_email_sender(), LoggingEmailSender)


# checks a configured key selects the real provider
def test_api_key_selects_the_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    monkeypatch.setenv("EMAIL_FROM_ADDRESS", "bookings@example.com")

    assert isinstance(create_email_sender(), ResendEmailSender)


# checks a provider key with no sender address fails loudly at startup
def test_api_key_without_a_from_address_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    monkeypatch.delenv("EMAIL_FROM_ADDRESS", raising=False)

    # silently sending from the wrong address is worse than not starting
    with pytest.raises(RuntimeError, match="EMAIL_FROM_ADDRESS"):
        create_email_sender()


# checks the logging sender writes the body out so a link is recoverable
def test_logging_sender_records_the_body(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # warning, not info: info is invisible at the default level, which
    # made the one sender whose job is to be read silent
    with caplog.at_level(logging.WARNING, logger="optometry.notifications.email"):
        LoggingEmailSender().send(MESSAGE)

    # the invite link has to be copyable out of the log in development
    assert "admin/invite/abc123" in caplog.text
    assert "front-desk@example.com" in caplog.text


# checks the payload matches what the provider expects
def test_provider_payload_shape() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = request.content.decode()
        return httpx.Response(200, json={"id": "sent"})

    with transport(handler) as client:
        ResendEmailSender(
            api_key="re_test_key",
            from_address="bookings@example.com",
            client=client,
        ).send(MESSAGE)

    assert captured["url"] == RESEND_ENDPOINT
    assert captured["auth"] == "Bearer re_test_key"

    body = str(captured["body"])

    assert '"from":"bookings@example.com"' in body.replace(" ", "")
    assert "front-desk@example.com" in body
    assert "You have been invited" in body


# checks a rejection is raised rather than silently dropped
@pytest.mark.parametrize("status", [400, 401, 403, 422, 429, 500])
def test_provider_rejection_raises(status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text="domain is not verified")

    with transport(handler) as client:
        sender = ResendEmailSender(
            api_key="re_test_key",
            from_address="bookings@example.com",
            client=client,
        )

        with pytest.raises(EmailDeliveryError) as failure:
            sender.send(MESSAGE)

    # the provider's reason is what makes a failing send diagnosable
    assert str(status) in str(failure.value)
    assert "domain is not verified" in str(failure.value)


# checks a network failure is raised as a delivery error, not an httpx one
def test_network_failure_raises_a_delivery_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to host")

    with transport(handler) as client:
        sender = ResendEmailSender(
            api_key="re_test_key",
            from_address="bookings@example.com",
            client=client,
        )

        # callers catch one exception type, not the provider's
        with pytest.raises(EmailDeliveryError, match="Could not reach"):
            sender.send(MESSAGE)


# checks the recording double keeps the message intact for assertions
def test_recording_sender_keeps_the_message() -> None:
    sender = RecordingEmailSender()

    sender.send(MESSAGE)

    assert sender.sent == [MESSAGE]
    assert sender.sent[0].subject == "You have been invited"
