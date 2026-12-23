"""Back-office EstoraCI : vérification des annonces, signalements, abonnements,
commissions, membres. Aucune annonce n'est publiée sans décision prise ici."""
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request

from backend.app.client.schema.estora import (
    ResolveReportParam,
    SetCertificationParam,
    SetRoleParam,
    SubscriptionDecisionParam,
    UpdateCommissionParam,
    VerificationParam,
)
from backend.app.client.service.estora_service import estora_service
from backend.common.enums import ReportStatus, SubscriptionStatus
from backend.common.response.response_schema import ResponseModel, response_base
from backend.common.security.permissions import DependsAdmin

router = APIRouter(prefix='/backoffice', tags=['Back-office'], dependencies=[DependsAdmin])


@router.get('/properties/pending', summary='Annonces en attente de vérification')
async def pending_properties(request: Request) -> ResponseModel:
    return response_base.success(request=request, data=await estora_service.admin_pending(admin=request.user))


@router.put('/properties/{pk}/verification', summary='Publier ou rejeter une annonce, fixer son statut juridique')
async def decide_property(request: Request, pk: Annotated[int, Path()], obj: VerificationParam) -> ResponseModel:
    data = await estora_service.admin_decide(pk=pk, admin=request.user, obj=obj)
    return response_base.success(request=request, data=data)


@router.get('/reports', summary='Signalements (ouverts par défaut)')
async def list_reports(
    request: Request, status: Annotated[ReportStatus | None, Query()] = ReportStatus.OUVERT
) -> ResponseModel:
    data = await estora_service.admin_reports(status=status.value if status else None)
    return response_base.success(request=request, data=data)


@router.put('/reports/{pk}', summary="Traiter un signalement, retirer l'annonce si nécessaire")
async def resolve_report(request: Request, pk: Annotated[int, Path()], obj: ResolveReportParam) -> ResponseModel:
    return response_base.success(request=request, data=await estora_service.admin_resolve_report(pk=pk, obj=obj))


@router.get('/subscriptions', summary="Demandes d'abonnement (en attente par défaut, les plus anciennes d'abord)")
async def list_subscriptions(
    request: Request, status: Annotated[SubscriptionStatus | None, Query()] = SubscriptionStatus.EN_ATTENTE
) -> ResponseModel:
    data = await estora_service.admin_subscriptions(status=status.value if status else None)
    return response_base.success(request=request, data=data)


@router.put('/subscriptions/{pk}/activate', summary='Activer un abonnement après réception du paiement')
async def activate_subscription(request: Request, pk: Annotated[int, Path()], obj: SubscriptionDecisionParam) -> ResponseModel:
    data = await estora_service.admin_activate_subscription(pk=pk, obj=obj)
    return response_base.success(request=request, data=data)


@router.put('/subscriptions/{pk}/cancel', summary='Annuler une demande ou un abonnement')
async def cancel_subscription(request: Request, pk: Annotated[int, Path()], obj: SubscriptionDecisionParam) -> ResponseModel:
    data = await estora_service.admin_cancel_subscription(pk=pk, obj=obj)
    return response_base.success(request=request, data=data)


@router.put('/dossiers/{pk}/commission', summary='Valider ou marquer payée une commission')
async def update_commission(request: Request, pk: Annotated[int, Path()], obj: UpdateCommissionParam) -> ResponseModel:
    return response_base.success(request=request, data=await estora_service.admin_update_commission(pk=pk, obj=obj))


@router.get('/members', summary='Membres (recherche par nom ou numéro)')
async def list_members(request: Request, q: Annotated[str | None, Query(max_length=100)] = None) -> ResponseModel:
    return response_base.success(request=request, data=await estora_service.admin_members(q=q))


@router.put('/members/{pk}/role', summary="Changer le rôle d'un membre")
async def set_role(request: Request, pk: Annotated[int, Path()], obj: SetRoleParam) -> ResponseModel:
    data = await estora_service.admin_set_role(pk=pk, admin=request.user, obj=obj)
    return response_base.success(request=request, data=data)


@router.put('/members/{pk}/certification', summary='Certifier un collaborateur')
async def set_certification(request: Request, pk: Annotated[int, Path()], obj: SetCertificationParam) -> ResponseModel:
    data = await estora_service.admin_set_certification(pk=pk, obj=obj)
    return response_base.success(request=request, data=data)
