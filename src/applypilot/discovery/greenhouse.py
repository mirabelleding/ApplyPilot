"""Greenhouse public Job Board API discovery."""
from applypilot.discovery.ats_common import fetch_json, normalized_job, plain_text, run_ats_crawl


def fetch_board(slug: str, meta: dict) -> list[dict]:
    payload = fetch_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
                         {"content": "true"})
    jobs = []
    for posting in payload["jobs"]:
        url = posting.get("absolute_url")
        job_id = posting.get("id")
        if job_id is not None and str(job_id).isdigit():
            # Keep the employer's posting URL for discovery, but use a
            # stable ATS URL for deduplication when the posting is custom-hosted.
            canonical_url = f"https://job-boards.greenhouse.io/{slug}/jobs/{job_id}"
        else:
            canonical_url = url
        job = normalized_job(posting.get("title"), (posting.get("location") or {}).get("name"),
                             plain_text(posting.get("content")), url or canonical_url, canonical_url)
        if job:
            jobs.append(job)
    return jobs


def run_greenhouse_discovery(employers: dict | None = None, workers: int = 1) -> dict:
    return run_ats_crawl("greenhouse", fetch_board, employers, workers)
