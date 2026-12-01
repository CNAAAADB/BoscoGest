from fastapi import HTTPException, Query, APIRouter, Depends, Request, UploadFile, File, Form, status
from fastapi.responses import FileResponse, RedirectResponse
from app.services.archive_covers import cover_path
from app.services.archive_reader import public_reader_key, read_archive_page
from app.services.legacy_archive_catalog import ArchiveCatalog, LegacyArchiveCatalog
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


@magazine_router.get("/archive/catalog", response_model=ArchiveCatalog)
async def get_archive_catalog(
    page: int = Query(1, ge=1),
    publication: Literal["Boletín Salesiano", "Don Bosco en España"] | None = None,
    current_user: User = Depends(get_current_active_user),
):
    catalog = legacy_archive_catalog.page(publication, page)
    if any(m.is_active for m in current_user.memberships):
        catalog.issues = [
            issue.model_copy(update={"has_cover": cover_path(issue.id).is_file()})
            for issue in catalog.issues
        ]
    return catalog


@magazine_router.get("/archive/{issue_id}/cover")
def get_archive_cover(issue_id: int, current_user: User = Depends(get_current_active_user)):
    if not any(m.is_active for m in current_user.memberships):
        raise HTTPException(403, "Para ver la portada necesitas ser socio activo")
    if issue_id < 1:
        raise HTTPException(404, "Portada no disponible")
    path = cover_path(issue_id)
    if not path.is_file():
        raise HTTPException(404, "Portada no disponible")
    return FileResponse(path, media_type="image/jpeg", headers={
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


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
