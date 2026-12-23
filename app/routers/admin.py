# app/routers/admin.py
"""
Routes du module ADMINISTRATION.

Réservées aux administrateurs (rôle `admin` ou superutilisateur). C'est ici
que se joue la promesse d'EstoraCI : aucune annonce n'est publiée, et aucun
titre n'est déclaré « vérifié », sans décision explicite d'un administrateur.
"""
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_async_db
from app.core.security import get_current_user
from app.plugins.advanced_auth.models import User
from app.schemas import estora as schemas
from app.services import estora_service

router = APIRouter()


# --- Vérification des annonces ---
@router.get(
    "/properties/pending", response_model=List[schemas.PropertyResponse],
    summary="Annonces en attente de vérification",
)
async def list_pending_properties(
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.admin_list_pending_properties(db, current_user)


@router.put(
    "/properties/{property_id}/verification", response_model=schemas.PropertyResponse,
    summary="Publier ou rejeter une annonce et fixer son statut juridique",
)
async def decide_property(
    property_id: uuid.UUID,
    decision: schemas.VerificationDecision,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.admin_decide_property(
        db, property_id, current_user, decision
    )


# --- Commissions ---
@router.put(
    "/dossiers/{dossier_id}/commission", response_model=schemas.DossierResponse,
    summary="Valider ou marquer payée la commission d'un dossier vendu",
)
async def update_commission(
    dossier_id: uuid.UUID,
    payload: schemas.CommissionUpdate,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.admin_update_commission(
        db, dossier_id, current_user, payload
    )


# --- Utilisateurs & collaborateurs ---
@router.get(
    "/users", response_model=List[schemas.AdminUserResponse],
    summary="Lister tous les utilisateurs",
)
async def list_users(
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.admin_list_users(db, current_user)


@router.put(
    "/users/{user_id}/role", response_model=schemas.AdminUserResponse,
    summary="Changer le rôle d'un utilisateur",
)
async def change_user_role(
    user_id: uuid.UUID,
    payload: schemas.RoleUpdateRequest,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.admin_change_user_role(
        db, user_id, current_user, payload.role
    )


@router.put(
    "/collaborators/{user_id}/certification", response_model=schemas.AdminUserResponse,
    summary="Certifier (ou retirer la certification d') un collaborateur",
)
async def set_certification(
    user_id: uuid.UUID,
    payload: schemas.CertificationUpdate,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.admin_set_certification(
        db, user_id, current_user, payload
    )


# --- Signalements d'annonces ---
@router.get(
    "/reports", response_model=List[schemas.ReportResponse],
    summary="Signalements d'annonces (ouverts par défaut)",
)
async def list_reports(
    status: Optional[schemas.ReportStatus] = "ouvert",
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.admin_list_reports(db, current_user, status)


@router.put(
    "/reports/{report_id}", response_model=schemas.ReportResponse,
    summary="Traiter un signalement, et retirer l'annonce si nécessaire",
)
async def resolve_report(
    report_id: uuid.UUID, decision: schemas.ReportResolution,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.admin_resolve_report(db, report_id, current_user, decision)


# --- Abonnements ---
@router.get(
    "/subscriptions", response_model=List[schemas.SubscriptionResponse],
    summary="Demandes d'abonnement (en attente par défaut, les plus anciennes d'abord)",
)
async def list_subscriptions(
    status: Optional[schemas.SubscriptionStatus] = "en_attente",
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.admin_list_subscriptions(db, current_user, status)


@router.put(
    "/subscriptions/{subscription_id}/activate", response_model=schemas.SubscriptionResponse,
    summary="Activer un abonnement après réception du paiement",
)
async def activate_subscription(
    subscription_id: uuid.UUID, decision: schemas.SubscriptionDecision,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.admin_activate_subscription(db, subscription_id, current_user, decision)


@router.put(
    "/subscriptions/{subscription_id}/cancel", response_model=schemas.SubscriptionResponse,
    summary="Annuler une demande ou un abonnement",
)
async def cancel_subscription(
    subscription_id: uuid.UUID, decision: schemas.SubscriptionDecision,
    db: AsyncSession = Depends(get_async_db),
    current_user: User = Depends(get_current_user),
):
    return await estora_service.admin_cancel_subscription(db, subscription_id, current_user, decision)
