"""Application-managed paths and directories."""
from applypilot_lab.runtime import config
from applypilot_lab.runtime.infrastructure.security import private_directory


def ensure_dirs():
    """Create all required directories."""

    for d in [
        config.APP_DIR, config.DB_DIR, config.SETTINGS_DIR,
        config.LOG_DIR, config.CHROME_WORKER_DIR,
        config.APPLY_WORKER_DIR, config.REVIEW_DIR, config.GMAIL_DIR,
    ]:
        private_directory(d)
