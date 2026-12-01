"""Serve a complete local copy of the public archive catalog in DEV.

Only discovery metadata is persisted. Keep the last complete copy if BoscoChat
times out; a user request never waits for the upstream pagination.
"""

import asyncio
import json
import logging
from pathlib import Path
from time import monotonic

import httpx
from pydantic import BaseModel, Field

PAGE_SIZE = 24
MAX_UPSTREAM_PAGES = 100
CACHE_SECONDS = 12 * 60 * 60
RETRY_SECONDS = 60 * 60
UPSTREAM_URL = "https://boscochat.com/api/archive/catalog"
SEED = Path(__file__).resolve().parents[1] / "data/archive_catalog.json"
logger = logging.getLogger(__name__)


class ArchiveIssue(BaseModel):
    id: int
    publication: str
    publication_year: int
    first_page: int
    has_cover: bool = False
    month: int | None = Field(default=None, ge=1, le=12)
    issue_number: int | None = Field(default=None, ge=1)


class ArchiveCatalog(BaseModel):
    issues: list[ArchiveIssue]
    has_more: bool


async def download_catalog() -> list[ArchiveIssue]:
    issues: dict[int, ArchiveIssue] = {}
    async with httpx.AsyncClient(timeout=15) as client:
        for page in range(1, MAX_UPSTREAM_PAGES + 1):
            response = await client.get(UPSTREAM_URL, params={"page": page})
            response.raise_for_status()
            batch = ArchiveCatalog.model_validate_json(response.content)
            if (batch.has_more and len(batch.issues) != PAGE_SIZE) or len(batch.issues) > PAGE_SIZE:
                raise ValueError("Invalid archive page size")
            for issue in batch.issues:
                if issue.id in issues:
                    raise ValueError("Archive changed during pagination")
                issues[issue.id] = issue
            if not batch.has_more:
                if not issues:
                    raise ValueError("Refusing to replace catalog with an empty response")
                return list(issues.values())
            await asyncio.sleep(2.5)  # Upstream allows 30 requests per minute.
    raise ValueError("Archive exceeds the DEV snapshot page limit")


class LegacyArchiveCatalog:
    def __init__(self, path: Path = SEED) -> None:
        self.issues = [ArchiveIssue.model_validate(row) for row in json.loads(path.read_text(encoding="utf-8"))]
        if path == SEED:
            dates = {
                (issue_id, year): (month, issue_number)
                for issue_id, year, month, issue_number in json.loads(
                    path.with_name("archive_issue_dates.json").read_text(encoding="utf-8")
                )
            }
            self.issues = [
                ArchiveIssue.model_validate({
                    **row.model_dump(),
                    "month": dates[row.id, row.publication_year][0],
                    "issue_number": dates[row.id, row.publication_year][1],
                })
                if row.publication == "Boletín Salesiano" and (row.id, row.publication_year) in dates else row
                for row in self.issues
            ]
        self.refresh_at = monotonic() + CACHE_SECONDS
        self.refresh_task: asyncio.Task | None = None

    def page(self, publication: str | None, page: int) -> ArchiveCatalog:
        if monotonic() >= self.refresh_at and (self.refresh_task is None or self.refresh_task.done()):
            self.refresh_task = asyncio.create_task(self.refresh())
        matches = self.issues if publication is None else [
            issue for issue in self.issues if issue.publication == publication
        ]
        offset = (page - 1) * PAGE_SIZE
        return ArchiveCatalog(issues=matches[offset:offset + PAGE_SIZE], has_more=len(matches) > offset + PAGE_SIZE)

    async def refresh(self) -> None:
        try:
            async with asyncio.timeout(25 * 60):
                fresh = await download_catalog()
                prior = {
                    (issue.id, issue.publication, issue.publication_year, issue.first_page): issue
                    for issue in self.issues if issue.month is not None
                }
                updated = []
                for item in fresh:
                    known = prior.get((item.id, item.publication, item.publication_year, item.first_page))
                    if known is not None and item.month is None:
                        item = item.model_copy(update={"month": known.month, "issue_number": known.issue_number})
                    updated.append(item)
                self.issues = updated
        except (httpx.HTTPError, TimeoutError, ValueError):
            logger.warning("BoscoChat catalog refresh failed; retaining last complete catalog")
            self.refresh_at = monotonic() + RETRY_SECONDS
        else:
            self.refresh_at = monotonic() + CACHE_SECONDS
