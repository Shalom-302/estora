"""Visites : sur place ou en vidéo WhatsApp."""
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi_limiter.depends import RateLimiter

from backend.app.client.schema.estora import CreateVisitParam, UpdateVisitStatusParam
from backend.app.client.service.estora_service import estora_service
from backend.common.response.response_schema import ResponseModel, response_base
from backend.common.security.jwt import DependsJwtAuth
from backend.common.security.permissions import is_collaborator

router = APIRouter(prefix='/visits', tags=['Visites'], dependencies=[DependsJwtAuth])


@router.post('', summary='Demander une visite', dependencies=[Depends(RateLimiter(times=20, minutes=10))])
async def create_visit(request: Request, obj: CreateVisitParam) -> ResponseModel:
    data = await estora_service.create_visit(user=request.user, obj=obj)
    return response_base.success(request=request, data=data)


@router.get('', summary='Mes visites (demandées, ou reçues sur mes biens)')
async def list_visits(
    request: Request,
    received: Annotated[bool, Query(description='Visites reçues sur mes biens (collaborateur)')] = False,
) -> ResponseModel:
    data = await estora_service.list_visits(user=request.user, received=received and is_collaborator(request.user))
    return response_base.success(request=request, data=data)


@router.put('/{pk}/status', summary="Confirmer, clôturer ou annuler une visite")
async def update_visit_status(request: Request, pk: Annotated[int, Path()], obj: UpdateVisitStatusParam) -> ResponseModel:
    data = await estora_service.update_visit_status(pk=pk, user=request.user, obj=obj)
    return response_base.success(request=request, data=data)
