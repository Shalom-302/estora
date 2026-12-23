# app/routers/properties.py
"""Routes du module BIENS (terrains et maisons) — catalogue, favoris, justificatifs."""
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_async_db
from app.core.security import get_current_user
from app.plugins.advanced_auth.models import User
from app.schemas import estora as schemas
from app.services import estora_service

router = APIRouter()


# --- READ ---
@router.get(
    "", response_model=List[schemas.PropertyResponse],
    summary="Rechercher des biens publiés (multicritères)",
)
async def list_properties(
    kind: Optional[schemas.PropertyKind] = Query(None, description="terrain | maison"),
    commune: Optional[str] = Query(None, max_length=120),
    document_type: Optional[schemas.DocumentType] = Query(None),
    q: Optional[str] = Query(None, max_length=120, description="Titre, commune ou quartier."),
    min_price: Optional[int] = Query(None, ge=0),
    max_price: Optional[int] = Query(None, ge=0),
    favorites_only: bool = Query(False),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.list_properties(
        db, current_user, kind=kind, commune=commune, document_type=document_type,
        q=q, min_price=min_price, max_price=max_price,
        favorites_only=favorites_only, skip=skip, limit=limit,
    )


@router.get(
    "/{property_id}", response_model=schemas.PropertyResponse,
    summary="Détail d'un bien",
)
async def get_property(
    property_id: uuid.UUID,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.get_property(db, property_id, current_user)


# --- CREATE ---
@router.post(
    "", response_model=schemas.PropertyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Soumettre un bien pour vérification (collaborateur)",
)
async def create_property(
    property_in: schemas.PropertyCreate,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.create_property(db, current_user, property_in)


# --- UPDATE ---
@router.put(
    "/{property_id}", response_model=schemas.PropertyResponse,
    summary="Modifier un bien (auteur ou admin)",
)
async def update_property(
    property_id: uuid.UUID,
    property_in: schemas.PropertyUpdate,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.update_property(db, property_id, current_user, property_in)


# --- DELETE ---
@router.delete("/{property_id}", summary="Supprimer un bien (auteur ou admin)")
async def delete_property(
    property_id: uuid.UUID,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    await estora_service.delete_property(db, property_id, current_user)
    return {"detail": "Bien supprimé."}


# --- Favoris ---
@router.post(
    "/{property_id}/favorite", response_model=schemas.FavoriteToggleResponse,
    summary="Ajouter / retirer un bien des favoris",
)
async def toggle_favorite(
    property_id: uuid.UUID,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.toggle_favorite(db, property_id, current_user)


# --- Justificatifs (ACD, titre foncier, plan de bornage...) ---
@router.post(
    "/{property_id}/documents", response_model=schemas.DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Joindre un justificatif (PDF, JPG ou PNG, 10 Mo max)",
)
async def add_document(
    property_id: uuid.UUID,
    doc_type: str = Form(..., max_length=40),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.add_document(db, property_id, current_user, doc_type, file)


@router.get(
    "/{property_id}/documents", response_model=List[schemas.DocumentResponse],
    summary="Lister les justificatifs d'un bien (auteur ou admin)",
)
async def list_documents(
    property_id: uuid.UUID,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.list_documents(db, property_id, current_user)


@router.get(
    "/{property_id}/documents/{document_id}/download",
    summary="Télécharger un justificatif (auteur ou admin)",
)
async def download_document(
    property_id: uuid.UUID,
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    path, file_name, content_type = await estora_service.get_document_file(
        db, property_id, document_id, current_user
    )
    return FileResponse(path, media_type=content_type, filename=file_name)


@router.post(
    "/{property_id}/report", response_model=schemas.ReportResponse, status_code=201,
    summary="Signaler une annonce (indisponible, fausse, inexistante...)",
)
async def report_property(
    property_id: uuid.UUID, report_in: schemas.ReportCreate,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.report_property(db, property_id, current_user, report_in)
