# app/routers/visits.py
"""Routes du module VISITES (sur place ou en vidéo WhatsApp)."""
import uuid
from typing import List

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_async_db
from app.core.security import get_current_user
from app.plugins.advanced_auth.models import User
from app.schemas import estora as schemas
from app.services import estora_service

router = APIRouter()


@router.get(
    "", response_model=List[schemas.VisitResponse],
    summary="Mes visites (demandées, et reçues sur mes biens pour un collaborateur)",
)
async def list_visits(
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.list_visits(db, current_user)


@router.post(
    "", response_model=schemas.VisitResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Demander une visite physique ou vidéo",
)
async def create_visit(
    visit_in: schemas.VisitCreate,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.create_visit(db, current_user, visit_in)


@router.put(
    "/{visit_id}/status", response_model=schemas.VisitResponse,
    summary="Confirmer, clôturer ou annuler une visite",
)
async def update_visit_status(
    visit_id: uuid.UUID,
    payload: schemas.VisitStatusUpdate,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.update_visit_status(
        db, visit_id, current_user, payload.status
    )
