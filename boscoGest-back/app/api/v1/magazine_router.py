import httpx
from pydantic import BaseModel, ValidationError
from fastapi import HTTPException, Query, APIRouter, Depends, Request, UploadFile, File, Form, status
from fastapi.responses import RedirectResponse
from app.services.archive_reader import public_reader_key, read_archive_page
from app.services.legacy_archive_catalog import LegacyArchiveCatalog
from typing import List, Literal
from app.models.user_model import User
from app.schemas.magazine import MagazineResponse, MagazineUpdate, MagazineDetails
from app.utils.auth import get_current_active_user
from app.services.magazine_service import MagazineService, get_magazine_service

magazine_router = APIRouter(prefix="/magazines", tags=["Magazine Management"])
legacy_archive_catalog = LegacyArchiveCatalog()


@magazine_router.post(
    "", response_model=MagazineResponse, status_code=status.HTTP_201_CREATED
)
async def create_magazine(
    title: str = Form(...),
    collection: str = Form(None),
    issue_number: str = Form(None),
    description: str = Form(None),
    entity_id: int = Form(...),
    file: UploadFile = File(...),
    request: Request = None,
    service: MagazineService = Depends(get_magazine_service),
    current_user: User = Depends(get_current_active_user),
):
    content = await file.read()
    return await service.create_magazine(
        title=title,
        entity_id=entity_id,
        file_contents=content,
        filename=file.filename,
        current_user=current_user,
        collection=collection,
        issue_number=issue_number,
        description=description,
        ip_address=request.client.host if request else None,
    )


@magazine_router.get("", response_model=List[MagazineDetails])
def get_magazines(
    skip: int = 0,
    limit: int = 100,
    service: MagazineService = Depends(get_magazine_service),
    current_user: User = Depends(get_current_active_user),
):
    return service.list_magazines(current_user, skip=skip, limit=limit)


class ArchiveIssue(BaseModel):
    id: int
    publication: str
    publication_year: int
    first_page: int


class ArchiveCatalog(BaseModel):
    issues: list[ArchiveIssue]
    has_more: bool


@magazine_router.get("/archive/catalog", response_model=ArchiveCatalog)
async def get_archive_catalog(
    page: int = Query(1, ge=1),
    publication: Literal["Boletín Salesiano", "Don Bosco en España"] | None = None,
    current_user: User = Depends(get_current_active_user),
):
    params: dict[str, int | str] = {"page": page}
    if publication is not None:
        params["publication"] = publication
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get("https://boscochat.com/api/archive/catalog", params=params)
            response.raise_for_status()
            if publication and response.headers.get("X-BoscoChat-Catalog-API") != "publication-filter-v1":
                async def fetch_page(page_number):
                    raw = await client.get("https://boscochat.com/api/archive/catalog", params={"page": page_number})
                    raw.raise_for_status()
                    return ArchiveCatalog.model_validate_json(raw.content)

                return ArchiveCatalog.model_validate(
                    await legacy_archive_catalog.filtered_page(fetch_page, publication, page)
                )
            return ArchiveCatalog.model_validate_json(response.content)
    except (httpx.HTTPError, ValidationError, TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="El archivo de BoscoChat no está disponible") from exc


@magazine_router.get("/archive/reader-key")
def archive_reader_key():
    return public_reader_key()


@magazine_router.get("/archive/{issue_id}/pages/{page_number}")
async def archive_page(issue_id: int, page_number: int, current_user: User = Depends(get_current_active_user)):
    if issue_id < 1 or not 1 <= page_number <= 5000:
        raise HTTPException(404, "Página no encontrada")
    if not any(m.is_active for m in current_user.memberships):
        raise HTTPException(403, "Para leer la revista necesitas ser socio activo")
    return await read_archive_page(issue_id, page_number, current_user.id)


@magazine_router.get("/{magazine_id}", response_model=MagazineDetails)
def get_magazine(
    magazine_id: int,
    service: MagazineService = Depends(get_magazine_service),
    current_user: User = Depends(get_current_active_user),
):
    return service.get_magazine(magazine_id, current_user)


@magazine_router.get("/{magazine_id}/file")
def get_magazine_file(
    magazine_id: int,
    service: MagazineService = Depends(get_magazine_service),
    current_user: User = Depends(get_current_active_user),
):
    url = service.get_magazine_file_url(magazine_id, current_user)
    return RedirectResponse(url=url)


@magazine_router.put("/{magazine_id}", response_model=MagazineResponse)
def update_magazine(
    magazine_id: int,
    magazine_update: MagazineUpdate,
    request: Request = None,
    service: MagazineService = Depends(get_magazine_service),
    current_user: User = Depends(get_current_active_user),
):
    return service.update_magazine(
        magazine_id,
        magazine_update,
        current_user,
        ip_address=request.client.host if request else None,
    )


@magazine_router.delete("/{magazine_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_magazine(
    magazine_id: int,
    request: Request = None,
    service: MagazineService = Depends(get_magazine_service),
    current_user: User = Depends(get_current_active_user),
):
    service.delete_magazine(
        magazine_id,
        current_user,
        ip_address=request.client.host if request else None,
    )
    return None
