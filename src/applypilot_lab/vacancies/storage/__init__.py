"""Vacancy database API."""
from applypilot_lab.vacancies.storage.connection import get_connection, close_connection
from applypilot_lab.vacancies.storage.schema import init_db, ensure_columns
from applypilot_lab.vacancies.storage.repository import get_stats, store_jobs, get_jobs_by_stage
