"""Diagnostics."""

import logging
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from applypilot_lab.runtime import config
from applypilot_lab.runtime.infrastructure.security import private_directory

logger = logging.getLogger(__name__)





def archive_review(
    worker_dir: Path,
    worker_id: int,
    job: dict,
) -> None:
    source = next(worker_dir.rglob("review.png"), None)

    if source is None or source.is_symlink() or not source.is_file():
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    title = re.sub(r"[^\w-]+", "_", job["title"])[:60]
    company = re.sub(r"[^\w-]+", "_", job.get("site") or "unknown")[:40]
    filename = f"{timestamp}_w{worker_id}_{company}_{title}.png"

    private_directory(config.REVIEW_DIR)
    if os.name == "posix":
        source.chmod(0o600)

    destination = config.REVIEW_DIR / filename
    shutil.move(source, destination)
    logger.info("Review saved: %s", destination)
