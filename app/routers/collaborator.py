# app/routers/collaborator.py
"""
Routes de l'ESPACE COLLABORATEUR.

Réservées aux rôles `collaborateur`, `agent_terrain` et `admin` : tableau de
bord, biens soumis (tous statuts), dossiers clients et commissions.
"""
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
    "/dashboard", response_model=schemas.DashboardResponse,
    summary="Compteurs du tableau de bord (biens, visites, commissions en FCFA)",
)
async def get_dashboard(
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.get_dashboard(db, current_user)


@router.get(
    "/properties", response_model=List[schemas.PropertyResponse],
    summary="Mes biens soumis, tous statuts confondus",
)
async def list_my_properties(
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.list_my_properties(db, current_user)


@router.get(
    "/dossiers", response_model=List[schemas.DossierResponse],
    summary="Mes dossiers clients",
)
async def list_dossiers(
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.list_dossiers(db, current_user)


@router.post(
    "/dossiers", response_model=schemas.DossierResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ouvrir un dossier client sur un bien publié",
)
async def create_dossier(
    dossier_in: schemas.DossierCreate,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.create_dossier(db, current_user, dossier_in)


@router.put(
    "/dossiers/{dossier_id}/stage", response_model=schemas.DossierResponse,
    summary="Faire avancer un dossier (contact → visite → offre → notaire → vendu)",
)
async def update_dossier_stage(
    dossier_id: uuid.UUID,
    payload: schemas.DossierStageUpdate,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.update_dossier_stage(
        db, dossier_id, current_user, payload.stage
    )


# --- Abonnements ---
@router.get(
    "/plans", response_model=List[schemas.PlanResponse],
    summary="Formules d'abonnement proposées",
)
async def list_plans():
    return estora_service.list_plans()


@router.get(
    "/subscriptions", response_model=List[schemas.SubscriptionResponse],
    summary="Mes abonnements et demandes",
)
async def list_my_subscriptions(
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.list_my_subscriptions(db, current_user)


@router.post(
    "/subscriptions", response_model=schemas.SubscriptionResponse, status_code=201,
    summary="Demander un abonnement (activé sous 48 h après paiement)",
)
async def request_subscription(
    sub_in: schemas.SubscriptionCreate,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.request_subscription(db, current_user, sub_in)
