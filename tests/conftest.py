"""Shared test fixtures."""

import logging
from collections.abc import Iterator
from logging.handlers import RotatingFileHandler

import pytest


@pytest.fixture(autouse=True)
def close_shiyan_log_handlers() -> Iterator[None]:
    """Release log files so Windows can clean up temporary test directories."""
    yield
    logger = logging.getLogger("shiyan")
    for handler in tuple(logger.handlers):
        if isinstance(handler, RotatingFileHandler):
            logger.removeHandler(handler)
            handler.close()
