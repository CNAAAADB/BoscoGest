import pytest
import httpx
from fastapi import HTTPException
import asyncio
from importlib import import_module
from types import SimpleNamespace

from app.api.v1.magazine_router import archive_page, get_archive_catalog
from app.services import archive_reader


def test_archive_catalog_forwards_source_and_preserves_pagination(monkeypatch):
    original_client = httpx.AsyncClient

    def upstream(request):
        assert request.url.params["publication"] == "Boletín Salesiano"
        assert request.url.params["page"] == "2"
        headers = {"X-BoscoChat-Catalog-API": "publication-filter-v1"}
        return httpx.Response(200, headers=headers, json={
            "issues": [{"id": 7, "publication": "Boletín Salesiano", "publication_year": 1887, "first_page": 1}],
            "has_more": True,
        })

    monkeypatch.setattr(archive_reader.httpx, "AsyncClient", lambda **kwargs: original_client(
        transport=httpx.MockTransport(upstream), **kwargs))
    catalog = asyncio.run(get_archive_catalog(page=2, publication="Boletín Salesiano", current_user=SimpleNamespace(id=1)))
    assert [issue.id for issue in catalog.issues] == [7]
    assert catalog.has_more


def test_legacy_catalog_filters_before_pagination_and_reuses_pages(monkeypatch):
    from app.services.legacy_archive_catalog import LegacyArchiveCatalog

    original_client = httpx.AsyncClient
    upstream_pages = []
    sources = ["Don Bosco en España", "Boletín Salesiano"]

    def upstream(request):
        page = int(request.url.params["page"])
        if "publication" not in request.url.params:
            upstream_pages.append(page)
        return httpx.Response(200, json={
            "issues": [{"id": i, "publication": sources[i % 2], "publication_year": 1887, "first_page": 1}
                       for i in range((page - 1) * 24 + 1, page * 24 + 1)],
            "has_more": page < 3,
        })

    monkeypatch.setattr(import_module("app.api.v1.magazine_router"), "legacy_archive_catalog", LegacyArchiveCatalog())
    monkeypatch.setattr(archive_reader.httpx, "AsyncClient", lambda **kwargs: original_client(
        transport=httpx.MockTransport(upstream), **kwargs))

    async def check():
        first = await get_archive_catalog(page=1, publication=sources[1], current_user=SimpleNamespace(id=1))
        second = await get_archive_catalog(page=2, publication=sources[1], current_user=SimpleNamespace(id=1))
        assert [i.id for i in first.issues] == list(range(1, 49, 2))
        assert [i.id for i in second.issues] == list(range(49, 73, 2))
        assert first.has_more and not second.has_more

    asyncio.run(check())
    assert upstream_pages == [1, 2, 3]


def test_archive_requires_active_membership():
    with pytest.raises(HTTPException) as error:
        asyncio.run(archive_page(7, 1, SimpleNamespace(id=1, memberships=[SimpleNamespace(is_active=False)])))
    assert error.value.status_code == 403


def test_archive_reader_relays_only_the_requested_page(monkeypatch):
    original_client = httpx.AsyncClient

    def upstream(request):
        assert request.headers["X-BoscoGest-Page"].startswith("bg-page-v1:7:2:15:")
        assert "Authorization" not in request.headers
        return httpx.Response(200, headers={"content-type": "image/jpeg", "X-Next-Page": "3"},
                              content=b"\xff\xd8sample")

    monkeypatch.setattr(archive_reader.httpx, "AsyncClient", lambda **kwargs: original_client(
        transport=httpx.MockTransport(upstream), **kwargs))
    response = asyncio.run(archive_page(7, 2, SimpleNamespace(id=15, memberships=[SimpleNamespace(is_active=True)])))
    assert response.headers["x-next-page"] == "3"
    assert response.headers["cache-control"] == "private, no-store"
