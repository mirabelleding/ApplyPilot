"""Connection."""

import sqlite3
import threading
from pathlib import Path

from applypilot_lab.runtime.config import DB_PATH

_local = threading.local()


def get_connection(
    db_path: Path | str | None = None,
) -> sqlite3.Connection:
    """Get a thread-local cached SQLite connection with WAL mode enabled.

    Each thread gets its own connection (required for SQLite thread safety).
    Connections are cached and reused within the same thread.

    Args:
        db_path: Override the default DB_PATH. Useful for testing.

    Returns:
        sqlite3.Connection configured with WAL mode and row factory.
    """
    path = str(db_path or DB_PATH)

    if not hasattr(_local, 'connections'):
        _local.connections = {}

    conn = _local.connections.get(path)

    if conn is not None:
        try:
            conn.execute("SELECT 1")

            return conn

        except sqlite3.ProgrammingError:
            pass

    conn = sqlite3.connect(path, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.row_factory = sqlite3.Row
    _local.connections[path] = conn

    return conn


def close_connection(db_path: Path | str | None = None) -> None:
    """Close the cached connection for the current thread."""
    path = str(db_path or DB_PATH)

    if hasattr(_local, 'connections'):
        conn = _local.connections.pop(path, None)

        if conn is not None:
            conn.close()
