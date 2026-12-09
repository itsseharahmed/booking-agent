"""Logging setup for the application's own loggers.

Nothing configured logging before this, so every logger.info in the
codebase went nowhere: the root logger's default level is WARNING.

Only the "optometry" logger is touched. Adding a handler to the root
logger instead would risk duplicating or reordering uvicorn's own
output, and uvicorn owns that configuration.
"""

import logging
import os
import sys

APP_LOGGER_NAME = "optometry"
DEFAULT_LEVEL = "INFO"


# reads the configured level, falling back rather than failing
def get_log_level() -> int:
    name = os.getenv("LOG_LEVEL", DEFAULT_LEVEL).strip().upper()
    level = logging.getLevelNamesMapping().get(name)

    if level is None:
        # a typo in an environment variable must not silence the logs
        logging.getLogger(APP_LOGGER_NAME).warning(
            "Unknown LOG_LEVEL %r; using %s", name, DEFAULT_LEVEL
        )
        return logging.INFO

    return level


# attaches one handler to the application's logger
def configure_logging() -> None:
    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.setLevel(get_log_level())

    # idempotent: create_app may run more than once in a test session
    if any(getattr(h, "_optometry", False) for h in logger.handlers):
        return

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s:%(name)s:%(message)s"))
    handler._optometry = True  # type: ignore[attr-defined]

    logger.addHandler(handler)

    # propagation stays on. uvicorn's default configuration attaches
    # handlers to its own loggers and leaves the root logger bare, so
    # nothing duplicates these records, and pytest's caplog fixture
    # captures through the root logger: switching it off makes every
    # log assertion in the suite silently unobservable.
    logger.propagate = True
