"""Catalogue des biens : recherche publique, publication, photos, justificatifs."""
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Path, Query, Request, Response, UploadFile
from fastapi_limiter.depends import RateLimiter

from backend.app.client.schema.estora import CreatePropertyParam, CreateReportParam, UpdatePropertyParam
from backend.app.client.service.estora_service import estora_service
from backend.common.enums import DocumentType, JustificatifType, PropertyKind
from backend.common.response.response_schema import ResponseModel, response_base
from backend.common.security.jwt import DependsJwtAuth
from backend.common.security.permissions import DependsCollaborator

router = APIRouter(prefix='/properties', tags=['Biens'])


def _viewer(request: Request):
    """Utilisateur connecté, ou None pour un visiteur (le catalogue est public)."""
    return request.user if request.auth and request.auth.scopes else None


@router.get('', summary='Rechercher des biens publiés')
async def list_properties(
    request: Request,
    kind: Annotated[PropertyKind | None, Query()] = None,
    commune: Annotated[str | None, Query(max_length=80)] = None,
    document_type: Annotated[DocumentType | None, Query()] = None,
    verified_only: Annotated[bool, Query(description='Titre vérifié par EstoraCI uniquement')] = False,
    min_price: Annotated[int | None, Query(ge=0)] = None,
    max_price: Annotated[int | None, Query(ge=0)] = None,
    min_surface: Annotated[int | None, Query(ge=0)] = None,
    max_surface: Annotated[int | None, Query(ge=0)] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    favorites_only: Annotated[bool, Query()] = False,
) -> ResponseModel:
    viewer = _viewer(request)
    data = await estora_service.list_properties(
        viewer=viewer,
        kind=kind.value if kind else None, commune=commune,
        document_type=document_type.value if document_type else None, verified_only=verified_only,
        min_price=min_price, max_price=max_price, min_surface=min_surface, max_surface=max_surface, q=q,
        # Sans compte, « mes favoris » ne renvoie rien plutôt que tout le catalogue.
        favorites_of=(viewer.id if viewer else -1) if favorites_only else None,
    )
    return response_base.success(request=request, data=data)


@router.post(
    '', summary='Soumettre un bien (part en vérification)',
    dependencies=[DependsCollaborator, Depends(RateLimiter(times=20, minutes=10))],
)
async def create_property(request: Request, obj: CreatePropertyParam) -> ResponseModel:
    data = await estora_service.create_property(user=request.user, obj=obj)
    return response_base.success(request=request, data=data)


@router.get('/{pk}', summary="Détail d'un bien")
async def get_property(request: Request, pk: Annotated[int, Path()]) -> ResponseModel:
    data = await estora_service.get_property(pk=pk, viewer=_viewer(request))
    return response_base.success(request=request, data=data)


@router.put('/{pk}', summary='Modifier mon bien', dependencies=[DependsCollaborator])
async def update_property(request: Request, pk: Annotated[int, Path()], obj: UpdatePropertyParam) -> ResponseModel:
    data = await estora_service.update_property(pk=pk, user=request.user, obj=obj)
    return response_base.success(request=request, data=data)


@router.delete('/{pk}', summary='Supprimer mon bien', dependencies=[DependsCollaborator])
async def delete_property(request: Request, pk: Annotated[int, Path()]) -> ResponseModel:
    await estora_service.delete_property(pk=pk, user=request.user)
    return response_base.success(request=request)


@router.post('/{pk}/favorite', summary='Ajouter ou retirer des favoris', dependencies=[DependsJwtAuth])
async def toggle_favorite(request: Request, pk: Annotated[int, Path()]) -> ResponseModel:
    data = await estora_service.toggle_favorite(pk=pk, user=request.user)
    return response_base.success(request=request, data=data)


@router.post(
    '/{pk}/report', summary='Signaler une annonce (indisponible, fausse, inexistante...)',
    dependencies=[DependsJwtAuth, Depends(RateLimiter(times=10, minutes=10))],
)
async def report_property(request: Request, pk: Annotated[int, Path()], obj: CreateReportParam) -> ResponseModel:
    data = await estora_service.report_property(pk=pk, user=request.user, obj=obj)
    return response_base.success(request=request, data=data)


@router.post(
    '/{pk}/photos', summary='Ajouter une photo (JPG, PNG, WEBP)',
    dependencies=[DependsCollaborator, Depends(RateLimiter(times=40, minutes=10))],
)
async def add_photo(request: Request, pk: Annotated[int, Path()], file: Annotated[UploadFile, File()]) -> ResponseModel:
    data = await estora_service.add_photo(pk=pk, user=request.user, file=file)
    return response_base.success(request=request, data=data)


@router.delete('/{pk}/photos/{index}', summary='Retirer une photo', dependencies=[DependsCollaborator])
async def remove_photo(
    request: Request, pk: Annotated[int, Path()], index: Annotated[int, Path(ge=0)]
) -> ResponseModel:
    data = await estora_service.remove_photo(pk=pk, user=request.user, index=index)
    return response_base.success(request=request, data=data)


@router.post(
    '/{pk}/documents', summary='Envoyer un justificatif foncier (PDF, JPG, PNG) : jamais public',
    dependencies=[DependsCollaborator, Depends(RateLimiter(times=30, minutes=10))],
)
async def add_document(
    request: Request,
    pk: Annotated[int, Path()],
    file: Annotated[UploadFile, File()],
    doc_type: Annotated[JustificatifType, Form()] = JustificatifType.AUTRE,
) -> ResponseModel:
    data = await estora_service.add_document(pk=pk, user=request.user, doc_type=doc_type.value, file=file)
    return response_base.success(request=request, data=data)


@router.get('/{pk}/documents', summary='Justificatifs de mon bien', dependencies=[DependsCollaborator])
async def list_documents(request: Request, pk: Annotated[int, Path()]) -> ResponseModel:
    data = await estora_service.list_documents(pk=pk, user=request.user)
    return response_base.success(request=request, data=data)


@router.get(
    '/{pk}/documents/{doc_id}/download', summary='Télécharger un justificatif (propriétaire ou admin)',
    dependencies=[DependsCollaborator],
)
async def download_document(request: Request, pk: Annotated[int, Path()], doc_id: Annotated[int, Path()]) -> Response:
    content, content_type, _name = await estora_service.download_document(pk=pk, doc_id=doc_id, user=request.user)
    return Response(
        content=content, media_type=content_type,
        headers={'Content-Disposition': f'attachment; filename="justificatif-{doc_id}"', 'Cache-Control': 'no-store'},
    )
