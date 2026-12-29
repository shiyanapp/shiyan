"""Tests for bounded application logging."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from shiyan.storage.logging_setup import configure_logging


def test_logging_is_file_backed_and_idempotent(tmp_path: Path) -> None:
    first_path = configure_logging(tmp_path)
    second_path = configure_logging(tmp_path)

    logger = logging.getLogger("shiyan")
    logger.info("safe startup test")
    for handler in logger.handlers:
        handler.flush()

    assert first_path == tmp_path / "shiyan.log"
    assert second_path == first_path
    file_handlers = [
        handler for handler in logger.handlers if isinstance(handler, RotatingFileHandler)
    ]
    assert len(file_handlers) == 1
    assert not logger.propagate
    assert "safe startup test" in first_path.read_text(encoding="utf-8")
