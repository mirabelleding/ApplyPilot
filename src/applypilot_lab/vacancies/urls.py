from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit


def normalize_linkedin_url(url: str) -> str:
    parsed = urlsplit(url)
    host = parsed.hostname or ""

    if host != "linkedin.com" and not host.endswith(".linkedin.com"):
        return url

    match = re.fullmatch(
        r"/jobs/view/(?:[^/]+-)?(\d+)/?",
        parsed.path,
    )

    if match:
        return f"https://www.linkedin.com/jobs/view/{match[1]}"

    if parsed.path.startswith(("/signup/", "/login", "/authwall")):
        params = parse_qs(parsed.query)

        for key in ("session_redirect", "redirect", "redirect_uri"):
            for target in params.get(key, []):
                normalized = normalize_linkedin_url(target)

                if re.fullmatch(
                    r"https://www\.linkedin\.com/jobs/view/\d+",
                    normalized,
                ):
                    return normalized

    return url