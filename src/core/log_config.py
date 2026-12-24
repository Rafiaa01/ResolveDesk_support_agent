
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

# Project root directory
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Log directory
LOG_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIR / "resolvedesk.log"


def configure_logging(
    level: int = logging.INFO,
) -> None:
    """
    Configure centralized application logging.

    Logs are written to:
    1. Console
    2. Rotating log file
    """

    LOG_DIR.mkdir(parents=True, exist_ok=True)

    root_logger = logging.getLogger()

    root_logger.setLevel(level)

    # Avoid adding duplicate handlers.
    if getattr(root_logger, "_resolvedesk_configured", False):
        return

    formatter = logging.Formatter(
        fmt=(
            "%(asctime)s | "
            "%(levelname)s | "
            "%(name)s | "
            "%(message)s"
        ),
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    # Rotating file handler
    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=5 * 1024 * 1024,  # 5 MB
        backupCount=5,
        encoding="utf-8",
    )

    file_handler.setFormatter(formatter)

    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)

    root_logger._resolvedesk_configured = True


def get_logger(name: str) -> logging.Logger:
    """
    Return a named logger for any project module.
    """

    return logging.getLogger(f"resolvedesk.{name}")
