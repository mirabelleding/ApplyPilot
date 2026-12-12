"""Vacancy database API."""
from applypilot_lab.vacancies.storage.connection import close_connection, get_connection
from applypilot_lab.vacancies.storage.repository import (
    get_jobs_by_stage,
    get_stats,
    store_jobs,
)
from applypilot_lab.vacancies.storage.schema import ensure_columns, init_db
