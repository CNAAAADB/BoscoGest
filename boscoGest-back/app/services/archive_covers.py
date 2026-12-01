"""Private, pre-rendered DEV cover assets; never fetch or render a PDF in a request."""

import os
from pathlib import Path

COVER_ROOT = Path(os.environ.get("ARCHIVE_COVER_DIRECTORY", "/app/archive-covers"))


def cover_path(issue_id: int) -> Path:
    return COVER_ROOT / f"{issue_id}.jpg"
