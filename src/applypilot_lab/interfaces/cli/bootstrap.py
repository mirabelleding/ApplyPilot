"""Bootstrap."""
from __future__ import annotations



def _bootstrap() -> None:
    """Common setup: load env, create dirs, init DB."""
    from applypilot_lab.runtime.config import ensure_dirs, load_env
    from applypilot_lab.vacancies.storage.schema import init_db

    load_env()
    ensure_dirs()
    init_db()
