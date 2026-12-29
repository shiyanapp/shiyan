"""Application logging with bounded, per-user files."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_MAX_LOG_BYTES = 1_048_576
_BACKUP_COUNT = 3


def configure_logging(logs_dir: Path, level: int = logging.INFO) -> Path:
    """Configure the Shiyan logger without accepting or formatting user content."""
    log_path = logs_dir / "shiyan.log"
    logger = logging.getLogger("shiyan")
    logger.setLevel(level)
    logger.propagate = False

    for handler in logger.handlers:
        if isinstance(handler, RotatingFileHandler) and Path(handler.baseFilename) == log_path:
            return log_path

    handler = RotatingFileHandler(
        log_path,
        maxBytes=_MAX_LOG_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    logger.addHandler(handler)
    return log_path
