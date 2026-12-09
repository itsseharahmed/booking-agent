"""Logging setup, which nothing configured before."""

import logging

import pytest

from optometry.core.logging import (
    APP_LOGGER_NAME,
    configure_logging,
    get_log_level,
)


@pytest.fixture(autouse=True)
def restore_logger() -> None:
    logger = logging.getLogger(APP_LOGGER_NAME)
    handlers = list(logger.handlers)
    level = logger.level
    propagate = logger.propagate

    yield

    logger.handlers = handlers
    logger.setLevel(level)
    logger.propagate = propagate


# checks the default level shows the app's own info records
def test_default_level_is_info(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOG_LEVEL", raising=False)

    assert get_log_level() == logging.INFO


# checks the level can be turned down in production
def test_level_comes_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LOG_LEVEL", "warning")

    assert get_log_level() == logging.WARNING


# checks a typo does not silence the logs entirely
def test_unknown_level_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "verbose")

    assert get_log_level() == logging.INFO


# checks repeated configuration does not duplicate output
def test_configure_is_idempotent() -> None:
    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.handlers = []

    configure_logging()
    configure_logging()
    configure_logging()

    assert len(logger.handlers) == 1


# checks records still reach the root logger, which is how tests see them
def test_records_still_propagate() -> None:
    logging.getLogger(APP_LOGGER_NAME).handlers = []

    configure_logging()

    # turning this off makes every caplog assertion in the suite
    # silently stop observing anything
    assert logging.getLogger(APP_LOGGER_NAME).propagate is True


# checks a message from a child logger actually reaches the handler
def test_child_logger_output_is_captured(
    caplog: pytest.LogCaptureFixture,
) -> None:
    logging.getLogger(APP_LOGGER_NAME).handlers = []
    configure_logging()

    with caplog.at_level(logging.INFO, logger=APP_LOGGER_NAME):
        logging.getLogger(f"{APP_LOGGER_NAME}.notifications.email").info("a reset link")

    assert "a reset link" in caplog.text
