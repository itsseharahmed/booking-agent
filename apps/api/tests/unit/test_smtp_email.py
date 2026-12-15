"""SMTP delivery (Gmail) and choosing the provider by EMAIL_PROVIDER."""

import smtplib
from email.message import EmailMessage as MimeMessage
from typing import ClassVar, Self

import pytest

from optometry.notifications.email import (
    EmailDeliveryError,
    EmailMessage,
    LoggingEmailSender,
    ResendEmailSender,
    SmtpEmailSender,
    create_email_sender,
)

MESSAGE = EmailMessage(
    to="patient@example.com",
    subject="Your appointment is booked",
    body="See you on Tuesday at 10:00 AM.",
)

APP_PASSWORD = "abcdefghijklmnop"


class FakeSMTP:
    """Records what the sender does instead of opening a connection."""

    instances: ClassVar[list["FakeSMTP"]] = []

    # set by a test to make one step fail
    fail_on: ClassVar[str | None] = None
    failure: ClassVar[Exception | None] = None

    def __init__(self, host: str, port: int, **kwargs) -> None:
        self.host = host
        self.port = port
        self.kwargs = kwargs
        self.steps: list[str] = []
        self.sent: list[MimeMessage] = []
        self.closed = False
        FakeSMTP.instances.append(self)

        self._maybe_fail("connect")

    def _maybe_fail(self, step: str) -> None:
        if FakeSMTP.fail_on == step:
            raise FakeSMTP.failure  # type: ignore[misc]

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info) -> None:
        self.closed = True

    def starttls(self, **kwargs) -> None:
        self.steps.append("starttls")
        self._maybe_fail("starttls")

    def login(self, username: str, password: str) -> None:
        self.steps.append(f"login:{username}:{password}")
        self._maybe_fail("login")

    def send_message(self, mime: MimeMessage) -> None:
        self.steps.append("send")
        self._maybe_fail("send")
        self.sent.append(mime)


@pytest.fixture(autouse=True)
def reset_fake() -> None:
    FakeSMTP.instances = []
    FakeSMTP.fail_on = None
    FakeSMTP.failure = None


def sender(port: int = 587, from_name: str | None = "Dr. Shaikh Optometry"):
    return SmtpEmailSender(
        host="smtp.gmail.com",
        port=port,
        username="drshaikh.clinic@gmail.com",
        password=APP_PASSWORD,
        from_address="drshaikh.clinic@gmail.com",
        from_name=from_name,
        smtp_factory=FakeSMTP,
        smtp_ssl_factory=FakeSMTP,
    )


# --- delivery --------------------------------------------------------------


def test_sends_a_plain_text_message_with_the_practice_name() -> None:
    sender().send(MESSAGE)

    [smtp] = FakeSMTP.instances
    [mime] = smtp.sent

    # quoted because of the period in "Dr."; mail apps show it unquoted
    assert mime["From"] == '"Dr. Shaikh Optometry" <drshaikh.clinic@gmail.com>'
    assert mime["To"] == "patient@example.com"
    assert mime["Subject"] == "Your appointment is booked"
    assert mime.get_content_type() == "text/plain"
    assert "Tuesday at 10:00 AM" in mime.get_content()
    assert smtp.closed


def test_without_a_name_the_sender_is_the_bare_address() -> None:
    sender(from_name=None).send(MESSAGE)

    assert FakeSMTP.instances[0].sent[0]["From"] == "drshaikh.clinic@gmail.com"


def test_port_587_encrypts_before_logging_in() -> None:
    sender(port=587).send(MESSAGE)

    steps = FakeSMTP.instances[0].steps

    # the password must never cross an unencrypted connection
    assert steps == [
        "starttls",
        f"login:drshaikh.clinic@gmail.com:{APP_PASSWORD}",
        "send",
    ]
    assert FakeSMTP.instances[0].kwargs["timeout"] == 10.0


def test_port_465_is_encrypted_from_the_start() -> None:
    sender(port=465).send(MESSAGE)

    smtp = FakeSMTP.instances[0]

    assert "starttls" not in smtp.steps
    assert "context" in smtp.kwargs
    assert smtp.steps[-1] == "send"


# --- failures --------------------------------------------------------------


def test_a_refused_login_says_what_to_check_without_the_password() -> None:
    FakeSMTP.fail_on = "login"
    FakeSMTP.failure = smtplib.SMTPAuthenticationError(
        535, b"Username and Password not accepted"
    )

    with pytest.raises(EmailDeliveryError) as failure:
        sender().send(MESSAGE)

    assert "app password" in str(failure.value)
    assert APP_PASSWORD not in str(failure.value)


@pytest.mark.parametrize(
    ("step", "error"),
    [
        ("connect", ConnectionRefusedError("refused")),
        ("connect", TimeoutError("timed out")),
        ("starttls", smtplib.SMTPNotSupportedError("no STARTTLS")),
        ("send", smtplib.SMTPRecipientsRefused({"patient@example.com": (550, b"no")})),
        ("send", smtplib.SMTPDataError(552, b"daily sending quota exceeded")),
    ],
)
def test_every_failure_becomes_a_delivery_error(step: str, error: Exception) -> None:
    FakeSMTP.fail_on = step
    FakeSMTP.failure = error

    # callers catch one exception type, whatever the transport
    with pytest.raises(EmailDeliveryError):
        sender().send(MESSAGE)


def test_a_line_break_in_a_header_is_refused() -> None:
    smuggled = EmailMessage(
        to="patient@example.com\nBcc: everyone@example.com",
        subject="Hello",
        body="Hi",
    )

    with pytest.raises(EmailDeliveryError, match="could not be built"):
        sender().send(smuggled)

    # refused before any connection was opened
    assert FakeSMTP.instances == []


# --- choosing the provider -------------------------------------------------


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in (
        "EMAIL_PROVIDER",
        "RESEND_API_KEY",
        "EMAIL_FROM_ADDRESS",
        "EMAIL_FROM_NAME",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
    ):
        monkeypatch.delenv(name, raising=False)

    return monkeypatch


def test_smtp_provider_builds_a_gmail_sender(clean_env) -> None:
    clean_env.setenv("EMAIL_PROVIDER", "smtp")
    clean_env.setenv("SMTP_USERNAME", "drshaikh.clinic@gmail.com")
    clean_env.setenv("SMTP_PASSWORD", APP_PASSWORD)

    built = create_email_sender()

    assert isinstance(built, SmtpEmailSender)
    # defaults: Gmail on 587, sending as the signed-in account
    assert built._host == "smtp.gmail.com"
    assert built._port == 587
    assert built._from_address == "drshaikh.clinic@gmail.com"


def test_provider_name_is_not_case_sensitive(clean_env) -> None:
    clean_env.setenv("EMAIL_PROVIDER", " SMTP ")
    clean_env.setenv("SMTP_USERNAME", "drshaikh.clinic@gmail.com")
    clean_env.setenv("SMTP_PASSWORD", APP_PASSWORD)

    assert isinstance(create_email_sender(), SmtpEmailSender)


def test_smtp_without_credentials_is_an_error(clean_env) -> None:
    clean_env.setenv("EMAIL_PROVIDER", "smtp")
    clean_env.setenv("SMTP_USERNAME", "drshaikh.clinic@gmail.com")

    # silently logging instead of sending would lose every email
    with pytest.raises(RuntimeError, match="SMTP_PASSWORD"):
        create_email_sender()


def test_a_bad_port_is_an_error(clean_env) -> None:
    clean_env.setenv("EMAIL_PROVIDER", "smtp")
    clean_env.setenv("SMTP_USERNAME", "drshaikh.clinic@gmail.com")
    clean_env.setenv("SMTP_PASSWORD", APP_PASSWORD)
    clean_env.setenv("SMTP_PORT", "five-eight-seven")

    with pytest.raises(RuntimeError, match="SMTP_PORT"):
        create_email_sender()


def test_switching_back_to_resend(clean_env) -> None:
    clean_env.setenv("EMAIL_PROVIDER", "resend")
    clean_env.setenv("RESEND_API_KEY", "re_test_key")
    clean_env.setenv("EMAIL_FROM_ADDRESS", "bookings@example.com")
    # leftover SMTP settings must not matter once the provider changes
    clean_env.setenv("SMTP_USERNAME", "drshaikh.clinic@gmail.com")

    assert isinstance(create_email_sender(), ResendEmailSender)


def test_resend_chosen_without_a_key_is_an_error(clean_env) -> None:
    clean_env.setenv("EMAIL_PROVIDER", "resend")

    with pytest.raises(RuntimeError, match="RESEND_API_KEY"):
        create_email_sender()


def test_log_provider_never_sends(clean_env) -> None:
    clean_env.setenv("EMAIL_PROVIDER", "log")
    clean_env.setenv("RESEND_API_KEY", "re_test_key")

    assert isinstance(create_email_sender(), LoggingEmailSender)


def test_an_unknown_provider_is_an_error(clean_env) -> None:
    clean_env.setenv("EMAIL_PROVIDER", "gmail")

    with pytest.raises(RuntimeError, match="smtp, resend or log"):
        create_email_sender()


def test_unset_provider_keeps_the_old_rule(clean_env) -> None:
    assert isinstance(create_email_sender(), LoggingEmailSender)

    clean_env.setenv("RESEND_API_KEY", "re_test_key")
    clean_env.setenv("EMAIL_FROM_ADDRESS", "bookings@example.com")

    assert isinstance(create_email_sender(), ResendEmailSender)
