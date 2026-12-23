"""Espace collaborateur : tableau de bord, biens, dossiers, abonnement."""
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request
from fastapi_limiter.depends import RateLimiter

from backend.app.client.schema.estora import (
    CreateDossierParam,
    CreateSubscriptionParam,
    UpdateDossierStageParam,
    UpdateProfileParam,
)
from backend.app.client.service.estora_service import estora_service
from backend.common.response.response_schema import ResponseModel, response_base
from backend.common.security.jwt import DependsJwtAuth
from backend.common.security.permissions import DependsCollaborator

router = APIRouter(prefix='/collaborator', tags=['Espace collaborateur'])


@router.get('/plans', summary="Formules d'abonnement (grille indicative)")
async def list_plans(request: Request) -> ResponseModel:
    return response_base.success(request=request, data=estora_service.list_plans())


@router.post(
    '/join', summary="Ouvrir mon espace collaborateur (la certification reste à l'administration)",
    dependencies=[DependsJwtAuth, Depends(RateLimiter(times=5, minutes=10))],
)
async def become_collaborator(request: Request, obj: UpdateProfileParam) -> ResponseModel:
    data = await estora_service.become_collaborator(user=request.user, obj=obj)
    return response_base.success(request=request, data=data)


@router.get('/dashboard', summary='Mes chiffres', dependencies=[DependsCollaborator])
async def dashboard(request: Request) -> ResponseModel:
    return response_base.success(request=request, data=await estora_service.dashboard(user=request.user))


@router.get('/properties', summary='Mes biens, tous statuts', dependencies=[DependsCollaborator])
async def my_properties(request: Request) -> ResponseModel:
    data = await estora_service.list_properties(viewer=request.user, mine=True)
    return response_base.success(request=request, data=data)


@router.get('/dossiers', summary='Mes dossiers clients', dependencies=[DependsCollaborator])
async def list_dossiers(request: Request) -> ResponseModel:
    return response_base.success(request=request, data=await estora_service.list_dossiers(user=request.user))


@router.post('/dossiers', summary='Ouvrir un dossier client', dependencies=[DependsCollaborator])
async def create_dossier(request: Request, obj: CreateDossierParam) -> ResponseModel:
    data = await estora_service.create_dossier(user=request.user, obj=obj)
    return response_base.success(request=request, data=data)


@router.put('/dossiers/{pk}/stage', summary="Faire avancer un dossier", dependencies=[DependsCollaborator])
async def update_dossier_stage(request: Request, pk: Annotated[int, Path()], obj: UpdateDossierStageParam) -> ResponseModel:
    data = await estora_service.update_dossier_stage(pk=pk, user=request.user, obj=obj)
    return response_base.success(request=request, data=data)


@router.get('/subscriptions', summary='Mes abonnements', dependencies=[DependsCollaborator])
async def my_subscriptions(request: Request) -> ResponseModel:
    return response_base.success(request=request, data=await estora_service.my_subscriptions(user=request.user))


@router.post(
    '/subscriptions', summary='Demander un abonnement (activé sous 48 h après paiement)',
    dependencies=[DependsCollaborator, Depends(RateLimiter(times=5, minutes=10))],
)
async def request_subscription(request: Request, obj: CreateSubscriptionParam) -> ResponseModel:
    data = await estora_service.request_subscription(user=request.user, obj=obj)
    return response_base.success(request=request, data=data)
