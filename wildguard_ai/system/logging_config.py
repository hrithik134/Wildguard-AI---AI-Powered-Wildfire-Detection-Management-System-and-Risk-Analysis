"""
Phase A: Rotating file logging with absolute path and directory safety.
Uses config-driven log_dir, max_bytes, backup_count. No relative paths; no print().
"""
import logging
import os
from logging.handlers import RotatingFileHandler

from .constants import LOG_FILENAME


def setup_logging(log_dir: str, max_bytes: int, backup_count: int) -> logging.Logger:
    """
    Initialize root logger with RotatingFileHandler.
    Creates log_dir if missing (os.makedirs(log_dir, exist_ok=True)).
    Uses absolute path only.
    """
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, LOG_FILENAME)
    # Prefer absolute path even if config passed relative
    log_path = os.path.abspath(log_path)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    # Avoid duplicate handlers if called more than once
    for h in list(root.handlers):
        root.removeHandler(h)

    handler = RotatingFileHandler(
        log_path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    handler.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    handler.setFormatter(formatter)
    root.addHandler(handler)

    return root
