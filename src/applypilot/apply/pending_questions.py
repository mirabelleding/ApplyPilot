"""Persist unanswered mandatory screening questions for manual profile review."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

from applypilot import config

_LOCK = threading.Lock()
_MARKER = re.compile(r"^PENDING_QUESTIONS:[ \t]*(.+)$", re.MULTILINE)


def _normalize(value: str) -> str:
    return " ".join(value.split()).casefold()


def parse_pending_questions(output: str) -> list[dict]:
    """Parse structured agent output; ignore malformed or oversized records."""
    matches = _MARKER.findall(output)
    if not matches:
        return []
    try:
        payload = json.loads(matches[-1])
    except (ValueError, TypeError):
        return []
    if not isinstance(payload, list):
        return []
    questions = []
    for item in payload[:50]:
        if not isinstance(item, dict):
            continue
        question = item.get("question")
        options = item.get("options", [])
        if not isinstance(question, str) or not question.strip() or len(question) > 4000:
            continue
        if not isinstance(options, list) or len(options) > 100 or any(
            not isinstance(option, str) or len(option) > 1000 for option in options
        ):
            continue
        questions.append({"question": question.strip(), "options": [o.strip() for o in options]})
    return questions


def record_pending_questions(output: str, job: dict, path: Path | None = None) -> int:
    """Collect questions without altering profile.json or approving answers.

    Deduplicate by question, options and source job; retain context for
    employer-specific questions. Serialize concurrent worker writes and
    replace the file atomically so readers never see a partial JSON document.
    """
    questions = parse_pending_questions(output)
    if not questions:
        return 0
    path = Path(path) if path is not None else config.APP_DIR / "pending_questions.json"
    now = datetime.now(timezone.utc).isoformat()
    job_url = job.get("url") or ""
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        entries = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        if not isinstance(entries, list) or any(not isinstance(item, dict) for item in entries):
            raise ValueError("pending_questions.json must contain an array of objects")
        def key(item):
            return (_normalize(item["question"]), tuple(sorted(_normalize(o) for o in item["options"])), item.get("job_url", ""))
        existing = {key(item): item for item in entries}
        for question in questions:
            entry = {**question, "job_url": job_url, "site": job.get("site"),
                     "title": job.get("title"), "first_seen": now, "last_seen": now,
                     "occurrences": 1}
            identity = key(entry)
            if identity in existing:
                existing[identity]["last_seen"] = now
                existing[identity]["occurrences"] = existing[identity].get("occurrences", 1) + 1
            else:
                entries.append(entry)
                existing[identity] = entry
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                             prefix=".pending-", suffix=".tmp", delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(entries, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return len(questions)
