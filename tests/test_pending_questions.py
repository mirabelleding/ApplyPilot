import json
from concurrent.futures import ThreadPoolExecutor

from applypilot.apply.pending_questions import parse_pending_questions, record_pending_questions


def test_parse_and_ignore_invalid_payload():
    assert parse_pending_questions('PENDING_QUESTIONS:invalid') == []
    assert parse_pending_questions('PENDING_QUESTIONS:[{"question":"", "options":[]}]') == []
    assert parse_pending_questions('PENDING_QUESTIONS:[{"question":"Travel?", "options":["Yes", "No"]}]') == [
        {"question": "Travel?", "options": ["Yes", "No"]}
    ]


def test_worker_writes_are_atomic_and_deduplicated(tmp_path):
    path = tmp_path / "pending_questions.json"
    job = {"url": "https://example.com/job/1", "site": "Example", "title": "Engineer"}
    output = 'PENDING_QUESTIONS:[{"question":"Travel?", "options":["Yes", "No"]}]'
    with ThreadPoolExecutor(max_workers=4) as workers:
        assert list(workers.map(lambda _: record_pending_questions(output, job, path), range(8))) == [1] * 8
    entries = json.loads(path.read_text())
    assert len(entries) == 1
    assert entries[0]["occurrences"] == 8
    assert entries[0]["job_url"] == job["url"]
