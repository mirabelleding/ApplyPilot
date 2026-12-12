"""Application-managed paths and directories."""
from applypilot import config
from applypilot.infrastructure.security import private_directory


def ensure_dirs():
    """Create all required directories."""

    for d in [
        config.APP_DIR, config.TAILORED_DIR, config.COVER_LETTER_DIR, config.LOG_DIR, config.CHROME_WORKER_DIR,
        config.APPLY_WORKER_DIR, config.REVIEW_DIR, config.GMAIL_DIR,
    ]:
        private_directory(d)
