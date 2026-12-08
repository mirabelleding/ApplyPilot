"""Ashby public Job Posting API discovery."""
from applypilot.discovery.ats_common import fetch_json, normalized_job, plain_text, run_ats_crawl


def fetch_board(slug: str, meta: dict) -> list[dict]:
    payload = fetch_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    jobs = []
    for posting in payload["jobs"]:
        if posting.get("isListed") is False:
            continue
        locations = [posting.get("location"), posting.get("workplaceType")]
        for location in posting.get("secondaryLocations") or []:
            locations.append(location.get("location") if isinstance(location, dict) else location)
        if posting.get("isRemote"):
            locations.append("Remote")
        location = " | ".join(dict.fromkeys(loc for loc in locations if loc))
        description = posting.get("descriptionPlain") or plain_text(posting.get("descriptionHtml"))
        job = normalized_job(posting.get("title"), location, description,
                             posting.get("jobUrl"), posting.get("applyUrl"))
        if job:
            jobs.append(job)
    return jobs


def run_ashby_discovery(employers: dict | None = None, workers: int = 1) -> dict:
    return run_ats_crawl("ashby", fetch_board, employers, workers)
