"""Compatibility for the DEV catalog while its upstream lacks source filtering."""

import asyncio
from time import monotonic

import httpx

PAGE_SIZE = 24
MAX_UPSTREAM_PAGES = 80
CACHE_SECONDS = 180


class LegacyArchiveCatalog:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.expires = 0.0
        self.issues: dict[int, dict] = {}
        self.next_page = 1
        self.complete = False

    async def filtered_page(self, fetch_page, publication: str, page: int) -> dict:
        offset = (page - 1) * PAGE_SIZE
        target = offset + PAGE_SIZE + 1
        async with asyncio.timeout(25), self.lock:
            if monotonic() >= self.expires:
                self.issues.clear()
                self.next_page = 1
                self.complete = False
                self.expires = monotonic() + CACHE_SECONDS

            def matches():
                return [issue for issue in self.issues.values() if issue["publication"] == publication]

            found = matches()
            while len(found) < target and not self.complete:
                if self.next_page > MAX_UPSTREAM_PAGES:
                    raise httpx.RequestError("Legacy archive catalog exceeds the page limit")
                catalog = await fetch_page(self.next_page)
                for issue in catalog.issues:
                    self.issues.setdefault(issue.id, issue.model_dump())
                self.next_page += 1
                self.complete = not catalog.has_more
                found = matches()
            return {"issues": found[offset:offset + PAGE_SIZE], "has_more": len(found) > offset + PAGE_SIZE}
