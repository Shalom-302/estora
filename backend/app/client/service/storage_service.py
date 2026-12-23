"""Stockage des fichiers EstoraCI dans MinIO.

Deux espaces distincts :
- les PHOTOS des biens, publiques, servies par ``GET /api/v1/media/...`` ;
- les JUSTIFICATIFS fonciers (ACD, titre foncier), dans un bucket privé sans
  aucune politique de lecture : ils ne sortent que par une route authentifiée,
  pour le propriétaire de l'annonce et l'administration.

L'extension annoncée ne prouve rien : la signature réelle du fichier est
contrôlée avant tout stockage.
"""
import io
import uuid

from anyio import to_thread

from backend.common.exception import errors
from backend.core.conf import settings

_SIGNATURES = {
    'pdf': (b'%PDF-',),
    'jpg': (b'\xff\xd8\xff',),
    'png': (b'\x89PNG\r\n\x1a\n',),
    'webp': (b'RIFF',),
}
_CONTENT_TYPES = {'pdf': 'application/pdf', 'jpg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}
PHOTO_TYPES = ('jpg', 'png', 'webp')
DOCUMENT_TYPES = ('pdf', 'jpg', 'png')


def sniff(content: bytes) -> str | None:
    """Type réel du fichier d'après ses premiers octets."""
    for ext, signatures in _SIGNATURES.items():
        if any(content.startswith(sig) for sig in signatures):
            if ext == 'webp' and content[8:12] != b'WEBP':
                continue
            return ext
    return None


def _client():
    from backend.common.cloud_storage import mstorage  # se connecte à MinIO à l'import

    return mstorage.client


def _ensure_private_bucket() -> None:
    client = _client()
    if not client.bucket_exists(settings.MINIO_PRIVATE_BUCKET_NAME):
        client.make_bucket(settings.MINIO_PRIVATE_BUCKET_NAME)  # aucune politique : privé


def _put(bucket: str, key: str, content: bytes, content_type: str) -> None:
    if bucket == settings.MINIO_PRIVATE_BUCKET_NAME:
        _ensure_private_bucket()
    _client().put_object(
        bucket_name=bucket, object_name=key, data=io.BytesIO(content),
        length=len(content), content_type=content_type,
    )


def _get(bucket: str, key: str) -> bytes:
    response = _client().get_object(bucket, key)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def _remove(bucket: str, key: str) -> None:
    _client().remove_object(bucket, key)


async def read_upload(file, allowed: tuple[str, ...], label: str) -> tuple[bytes, str]:
    """Lit un envoi borné en taille et renvoie (contenu, type réel)."""
    content = await file.read(settings.UPLOAD_MAX_BYTES + 1)
    if len(content) > settings.UPLOAD_MAX_BYTES:
        raise errors.ForbiddenError(msg='Fichier trop volumineux (10 Mo maximum).')
    if not content:
        raise errors.ForbiddenError(msg='Le fichier est vide.')
    ext = sniff(content)
    if ext not in allowed:
        raise errors.ForbiddenError(msg=f'Format non accepté. Envoyez {label}.')
    return content, ext


async def store_photo(property_id: int, content: bytes, ext: str) -> str:
    key = f'properties/{property_id}/{uuid.uuid4().hex}.{ext}'
    await to_thread.run_sync(_put, settings.MINIO_BUCKET_NAME, key, content, _CONTENT_TYPES[ext])
    return key


async def store_document(property_id: int, content: bytes, ext: str) -> str:
    key = f'documents/{property_id}/{uuid.uuid4().hex}.{ext}'
    await to_thread.run_sync(_put, settings.MINIO_PRIVATE_BUCKET_NAME, key, content, _CONTENT_TYPES[ext])
    return key


async def load_photo(key: str) -> bytes:
    return await to_thread.run_sync(_get, settings.MINIO_BUCKET_NAME, key)


async def load_document(key: str) -> bytes:
    return await to_thread.run_sync(_get, settings.MINIO_PRIVATE_BUCKET_NAME, key)


async def delete_photo(key: str) -> None:
    try:
        await to_thread.run_sync(_remove, settings.MINIO_BUCKET_NAME, key)
    except Exception:  # noqa: BLE001 - un fichier orphelin ne doit pas bloquer la suppression
        pass


async def delete_document(key: str) -> None:
    try:
        await to_thread.run_sync(_remove, settings.MINIO_PRIVATE_BUCKET_NAME, key)
    except Exception:  # noqa: BLE001
        pass


def content_type_for(ext: str) -> str:
    return _CONTENT_TYPES.get(ext, 'application/octet-stream')
