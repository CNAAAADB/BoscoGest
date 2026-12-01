import pytest
import httpx
from fastapi import HTTPException
import asyncio
from importlib import import_module
from types import SimpleNamespace

from app.api.v1.magazine_router import archive_page, get_archive_catalog
from app.services import archive_reader


def test_archive_catalog_filters_before_pagination_without_network(monkeypatch, tmp_path):
    from app.services.legacy_archive_catalog import LegacyArchiveCatalog
    import json

    seed = tmp_path / "catalog.json"
    sources = ["Don Bosco en España", "Boletín Salesiano"]
    seed.write_text(json.dumps([
        {"id": i, "publication": sources[i % 2], "publication_year": 1887, "first_page": 1}
        for i in range(1, 73)
    ]))
    router = import_module("app.api.v1.magazine_router")
    monkeypatch.setattr(router, "legacy_archive_catalog", LegacyArchiveCatalog(seed))
    monkeypatch.setattr(router, "cover_path", lambda id: tmp_path / f"{id}.jpg")
    (tmp_path / "3.jpg").write_bytes(b"sample")
    monkeypatch.setattr(archive_reader.httpx, "AsyncClient", lambda **kwargs: pytest.fail("unexpected XHR"))

    async def check():
        member = SimpleNamespace(id=1, memberships=[SimpleNamespace(is_active=True)])
        inactive = SimpleNamespace(id=2, memberships=[])
        first = await get_archive_catalog(page=1, publication=sources[1], current_user=member)
        second = await get_archive_catalog(page=2, publication=sources[1], current_user=member)
        assert [i.id for i in first.issues] == list(range(1, 49, 2))
        assert [i.id for i in second.issues] == list(range(49, 73, 2))
        assert first.has_more and not second.has_more
        assert [i.id for i in first.issues if i.has_cover] == [3]
        assert not any(i.has_cover for i in (await get_archive_catalog(
            page=1, publication=None, current_user=inactive,
        )).issues)

    asyncio.run(check())


def test_failed_catalog_refresh_keeps_last_complete_snapshot(monkeypatch):
    legacy = import_module("app.services.legacy_archive_catalog")
    catalog = legacy.LegacyArchiveCatalog()
    before = catalog.issues

    async def fail():
        raise httpx.ReadTimeout("upstream timeout")

    monkeypatch.setattr(legacy, "download_catalog", fail)
    asyncio.run(catalog.refresh())
    assert catalog.issues is before
    assert len(before) >= 1427


def test_precomputed_cover_requires_active_member_and_never_redirects(monkeypatch, tmp_path):
    router = import_module("app.api.v1.magazine_router")
    thumb = tmp_path / "7.jpg"
    thumb.write_bytes(b"sample")
    monkeypatch.setattr(router, "cover_path", lambda id: tmp_path / f"{id}.jpg")
    with pytest.raises(HTTPException) as error:
        router.get_archive_cover(7, SimpleNamespace(memberships=[]))
    assert error.value.status_code == 403
    member = SimpleNamespace(memberships=[SimpleNamespace(is_active=True)])
    response = router.get_archive_cover(7, member)
    assert response.path == thumb
    assert response.media_type == "image/jpeg"
    assert response.headers["cache-control"] == "private, no-store"
    with pytest.raises(HTTPException) as missing:
        router.get_archive_cover(8, member)
    assert missing.value.status_code == 404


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


def test_catalog_refresh_retains_verified_months_for_matching_issues_only(monkeypatch, tmp_path):
    import json
    from app.services import legacy_archive_catalog as legacy

    base = {"publication": "Boletín Salesiano", "publication_year": 1969, "first_page": 1}
    seed = tmp_path / "catalog.json"
    seed.write_text(json.dumps([
        {**base, "id": 4, "month": 6, "issue_number": 6},
        {**base, "id": 5, "month": 7, "issue_number": 7},
    ]))
    catalog = legacy.LegacyArchiveCatalog(seed)

    async def download():
        return [
            legacy.ArchiveIssue(id=4, **base),
            legacy.ArchiveIssue(id=5, **{**base, "publication_year": 1970}),
            legacy.ArchiveIssue(id=6, **base),
        ]

    monkeypatch.setattr(legacy, "download_catalog", download)
    asyncio.run(catalog.refresh())
    assert [(issue.month, issue.issue_number) for issue in catalog.issues] == [(6, 6), (None, None), (None, None)]
