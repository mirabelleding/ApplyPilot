"""Lever public Postings API discovery."""
from applypilot.discovery.ats_common import fetch_json, normalized_job, plain_text, run_ats_crawl


def fetch_board(slug: str, meta: dict) -> list[dict]:
    region = meta.get("region", "global")
    host = "api.eu.lever.co" if region == "eu" else "api.lever.co"
    payload = fetch_json(f"https://{host}/v0/postings/{slug}", {"mode": "json"})
    jobs = []
    for posting in payload:
        cats = posting.get("categories") or {}
        locations = [cats.get("location"), *(cats.get("allLocations") or []), posting.get("workplaceType")]
        location = " | ".join(dict.fromkeys(loc for loc in locations if loc))
        parts = [plain_text(posting.get("description"))]
        for section in posting.get("lists") or []:
            parts += [plain_text(section.get("text")), plain_text(section.get("content"))]
        parts.append(plain_text(posting.get("additional")))
        job = normalized_job(posting.get("text"), location, "\n".join(p for p in parts if p),
                             posting.get("hostedUrl"), posting.get("applyUrl"))
        if job:
            jobs.append(job)
    return jobs


def run_lever_discovery(employers: dict | None = None, workers: int = 1) -> dict:
    return run_ats_crawl("lever", fetch_board, employers, workers)
