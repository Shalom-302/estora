"""Photos des biens, servies par l'API (MinIO n'a pas de route publique)."""
import re
from typing import Annotated

from fastapi import APIRouter, Path, Response

from backend.app.client.service import storage_service
from backend.common.exception import errors

router = APIRouter(prefix='/media', tags=['Médias'])

# Seules les clés générées par le serveur sont servies : aucune traversée possible,
# et le bucket privé des justificatifs n'est jamais atteignable par cette route.
_KEY_RE = re.compile(r'^properties/\d+/[0-9a-f]{32}\.(jpg|png|webp)$')


@router.get('/{key:path}', summary="Photo d'un bien")
async def get_media(key: Annotated[str, Path()]) -> Response:
    match = _KEY_RE.match(key)
    if not match:
        raise errors.NotFoundError(msg='Fichier introuvable.')
    try:
        content = await storage_service.load_photo(key)
    except Exception as exc:  # noqa: BLE001
        raise errors.NotFoundError(msg='Fichier introuvable.') from exc
    return Response(
        content=content, media_type=storage_service.content_type_for(match.group(1)),
        headers={'Cache-Control': 'public, max-age=604800, immutable', 'X-Content-Type-Options': 'nosniff'},
    )
