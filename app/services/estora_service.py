"""
Couche service du domaine « EstoraCI ».

Rôle de cette couche (identique au domaine Faith) :
- appliquer la logique métier et les règles de permission par rôle ;
- orchestrer les appels CRUD ;
- construire les schémas de réponse (`*Response`) avec leurs champs calculés.

Règles de permission :
- consulter les biens PUBLIÉS, mettre en favori, demander une visite
  → tout utilisateur authentifié ;
- soumettre un bien, joindre des justificatifs, suivre des dossiers
  → collaborateur, agent terrain, admin ;
- modifier / supprimer un bien, lire ses justificatifs → son auteur ou un admin ;
- publier / rejeter une annonce, fixer le statut juridique, valider une
  commission, certifier un collaborateur, changer un rôle → admin uniquement.

Un bien soumis n'est JAMAIS visible des acheteurs avant la décision d'un
administrateur : c'est la garantie « bien vérifié » d'EstoraCI.
"""
import datetime
import os
import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.crud.crud_estora import (
    crud_collaborator_profile, crud_dossier, crud_property,
    crud_property_document, crud_property_favorite, crud_visit,
    crud_property_report, crud_subscription,
)
from app.plugins.advanced_auth.models import Role, User
from app.schemas import estora as schemas

# Rôles autorisés à soumettre des biens et à suivre des dossiers.
COLLABORATOR_ROLES = {"collaborateur", "agent_terrain", "admin"}

# HYPOTHÈSE À VALIDER avec le métier : commission du collaborateur estimée à
# 2 % du prix de vente. Surchargée par la variable d'environnement
# `ESTORA_COMMISSION_RATE` (ex. "0.03"). L'admin peut corriger le montant
# réel au moment de la validation.
DEFAULT_COMMISSION_RATE = float(os.getenv("ESTORA_COMMISSION_RATE", "0.02"))

# --- Stockage des justificatifs (jamais servi en statique) ---
UPLOAD_ROOT = Path(__file__).resolve().parents[2] / "uploads" / "estora"
ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 Mo


# ---------------------------------------------------------------------------
# Helpers : rôles & permissions
# ---------------------------------------------------------------------------
def _role_name(user) -> str:
    """Nom du rôle de l'utilisateur, en minuscules (chaîne vide si absent)."""
    role = getattr(user, "role", None)
    return role.name.lower() if role and role.name else ""


def _is_admin(user) -> bool:
    return getattr(user, "is_superuser", False) or _role_name(user) == "admin"


def _is_collaborator(user) -> bool:
    return _is_admin(user) or _role_name(user) in COLLABORATOR_ROLES


def _require_collaborator(user) -> None:
    if _is_collaborator(user):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Action réservée aux collaborateurs EstoraCI.",
    )


def _require_owner_or_admin(user, owner_id: uuid.UUID) -> None:
    if user.id == owner_id or _is_admin(user):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Vous ne pouvez agir que sur vos propres biens et dossiers.",
    )


def _require_admin(user) -> None:
    if _is_admin(user):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Accès réservé aux administrateurs.",
    )


def _not_found(what: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} introuvable.")


# ---------------------------------------------------------------------------
# Helpers : construction des réponses
# ---------------------------------------------------------------------------
def _full_name(user) -> str:
    return f"{user.first_name or ''} {user.last_name or ''}".strip() or user.username


def _to_property_response(
    prop, current_user_id: uuid.UUID, profiles: dict, sales: dict,
) -> schemas.PropertyResponse:
    owner = prop.owner
    profile = profiles.get(prop.owner_id)
    return schemas.PropertyResponse(
        id=prop.id,
        title=prop.title,
        description=prop.description or "",
        kind=prop.kind,
        transaction=prop.transaction,
        price=prop.price,
        area_m2=prop.area_m2,
        price_per_m2=round(prop.price / prop.area_m2) if prop.area_m2 else 0,
        commune=prop.commune,
        quartier=prop.quartier,
        bedrooms=prop.bedrooms,
        document_type=prop.document_type,
        legal_status=prop.legal_status,
        status=prop.status,
        verified_at=prop.verified_at,
        verification_note=prop.verification_note,
        photos=list(prop.photos or []),
        features=list(prop.features or []),
        is_favorite=any(f.user_id == current_user_id for f in prop.favorites),
        documents_count=len(prop.documents),
        created_at=prop.created_at,
        collaborator=schemas.CollaboratorMini(
            id=owner.id,
            username=owner.username,
            full_name=_full_name(owner),
            avatar_url=owner.profile_picture,
            is_certified=bool(profile and profile.is_certified),
            sales_count=sales.get(prop.owner_id, 0),
            phone=(profile.whatsapp_phone if profile else None) or owner.phone_number,
        ),
    )


async def _build_property_responses(
    db: AsyncSession, props: list, current_user_id: uuid.UUID
) -> List[schemas.PropertyResponse]:
    """Charge en 2 requêtes les fiches collaborateur et les compteurs de ventes."""
    owner_ids = [p.owner_id for p in props]
    profiles = await crud_collaborator_profile.get_map(db, owner_ids)
    sales = await crud_dossier.sales_count_map(db, owner_ids)
    return [_to_property_response(p, current_user_id, profiles, sales) for p in props]


def _to_visit_response(visit) -> schemas.VisitResponse:
    return schemas.VisitResponse(
        id=visit.id,
        property_id=visit.property_id,
        property_title=visit.property.title if visit.property else "",
        mode=visit.mode,
        scheduled_at=visit.scheduled_at,
        status=visit.status,
        note=visit.note,
        requester_name=_full_name(visit.requester) if visit.requester else None,
        created_at=visit.created_at,
    )


def _to_dossier_response(dossier) -> schemas.DossierResponse:
    return schemas.DossierResponse(
        id=dossier.id,
        client_name=dossier.client_name,
        client_phone=dossier.client_phone,
        property_id=dossier.property_id,
        property_title=dossier.property.title if dossier.property else "",
        stage=dossier.stage,
        commission_amount=dossier.commission_amount,
        commission_status=dossier.commission_status,
        updated_at=dossier.updated_at,
    )


def _to_document_response(doc) -> schemas.DocumentResponse:
    return schemas.DocumentResponse(
        id=doc.id,
        doc_type=doc.doc_type,
        file_name=doc.file_name,
        # URL protégée : le téléchargement repasse par les contrôles d'accès.
        file_url=f"/api/properties/{doc.property_id}/documents/{doc.id}/download",
        size_bytes=doc.size_bytes,
        created_at=doc.created_at,
    )


# ===========================================================================
# BIENS
# ===========================================================================
async def list_properties(
    db: AsyncSession, current_user, *, kind=None, commune=None, document_type=None,
    q=None, min_price=None, max_price=None, favorites_only: bool = False,
    skip: int = 0, limit: int = 50,
) -> List[schemas.PropertyResponse]:
    """Catalogue public : uniquement les biens PUBLIÉS (donc vérifiés)."""
    props = await crud_property.search(
        db, status="publie", kind=kind, commune=commune,
        document_type=document_type, q=q, min_price=min_price, max_price=max_price,
        favorite_of=current_user.id if favorites_only else None,
        skip=skip, limit=limit,
    )
    return await _build_property_responses(db, props, current_user.id)


async def get_property(
    db: AsyncSession, property_id: uuid.UUID, current_user
) -> schemas.PropertyResponse:
    prop = await crud_property.get(db, property_id)
    # Un bien non publié n'existe pas pour le public : 404 (et non 403) pour
    # ne pas révéler l'existence d'annonces en attente.
    if not prop or (
        prop.status not in ("publie", "vendu")
        and prop.owner_id != current_user.id
        and not _is_admin(current_user)
    ):
        raise _not_found("Bien")
    return (await _build_property_responses(db, [prop], current_user.id))[0]


async def create_property(
    db: AsyncSession, current_user, property_in: schemas.PropertyCreate
) -> schemas.PropertyResponse:
    _require_collaborator(current_user)
    await _check_listing_quota(db, current_user)
    # Toute soumission part en vérification, avec un statut juridique « en cours » :
    # seul un admin peut déclarer un titre « vérifié ».
    prop = await crud_property.create(
        db, owner_id=current_user.id, property_in=property_in,
        legal_status="en_cours", status="en_verification",
    )
    prop = await crud_property.get(db, prop.id)  # recharge les relations
    return (await _build_property_responses(db, [prop], current_user.id))[0]


async def update_property(
    db: AsyncSession, property_id: uuid.UUID, current_user,
    property_in: schemas.PropertyUpdate,
) -> schemas.PropertyResponse:
    prop = await crud_property.get(db, property_id)
    if not prop:
        raise _not_found("Bien")
    _require_owner_or_admin(current_user, prop.owner_id)
    await crud_property.update(db, prop, property_in)
    # Une annonce publiée modifiée par son auteur repasse en vérification :
    # le prix, la surface ou le titre affichés doivent rester ceux contrôlés.
    if prop.status == "publie" and not _is_admin(current_user):
        prop.status = "en_verification"
        prop.legal_status = "en_cours"
        prop.verified_at = None
        await crud_property.save(db, prop)
    prop = await crud_property.get(db, property_id)
    return (await _build_property_responses(db, [prop], current_user.id))[0]


async def delete_property(db: AsyncSession, property_id: uuid.UUID, current_user) -> None:
    prop = await crud_property.get(db, property_id)
    if not prop:
        raise _not_found("Bien")
    _require_owner_or_admin(current_user, prop.owner_id)
    for doc in list(prop.documents):
        _delete_file(doc.storage_path)
    await crud_property.remove(db, prop)


async def toggle_favorite(
    db: AsyncSession, property_id: uuid.UUID, current_user
) -> schemas.FavoriteToggleResponse:
    prop = await crud_property.get(db, property_id)
    if not prop or prop.status != "publie":
        raise _not_found("Bien")
    existing = await crud_property_favorite.get(
        db, user_id=current_user.id, property_id=property_id
    )
    if existing:
        await crud_property_favorite.remove(db, existing)
        return schemas.FavoriteToggleResponse(is_favorite=False)
    await crud_property_favorite.create(
        db, user_id=current_user.id, property_id=property_id
    )
    return schemas.FavoriteToggleResponse(is_favorite=True)


# ===========================================================================
# JUSTIFICATIFS
# ===========================================================================
def _resolve_storage_path(storage_path: str) -> Path:
    """Chemin absolu d'un justificatif, garanti À L'INTÉRIEUR de `UPLOAD_ROOT`."""
    path = (UPLOAD_ROOT / storage_path).resolve()
    if UPLOAD_ROOT.resolve() not in path.parents:
        raise _not_found("Document")
    return path


def _delete_file(storage_path: str) -> None:
    try:
        _resolve_storage_path(storage_path).unlink(missing_ok=True)
    except (HTTPException, OSError):
        pass  # le fichier a déjà disparu : la ligne en base sera supprimée


_SIGNATURES = {
    ".pdf": (b"%PDF-",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
}


def _matches_signature(extension: str, content: bytes) -> bool:
    """Vrai si les premiers octets correspondent au format annoncé."""
    return any(content.startswith(sig) for sig in _SIGNATURES.get(extension, ()))


async def add_document(
    db: AsyncSession, property_id: uuid.UUID, current_user,
    doc_type: str, file: UploadFile,
) -> schemas.DocumentResponse:
    prop = await crud_property.get(db, property_id)
    if not prop:
        raise _not_found("Bien")
    _require_owner_or_admin(current_user, prop.owner_id)

    original_name = os.path.basename(file.filename or "document")
    extension = os.path.splitext(original_name)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Format non accepté. Envoyez un PDF, un JPG ou un PNG.",
        )

    # Lecture bornée : on refuse dès que la limite est dépassée.
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Fichier trop volumineux (10 Mo maximum).",
        )
    if not content:
        raise HTTPException(status_code=400, detail="Le fichier est vide.")
    # L'extension ne prouve rien : on vérifie la signature réelle du fichier.
    if not _matches_signature(extension, content):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le contenu du fichier ne correspond pas à son format.",
        )

    # Le nom sur disque est généré : le nom d'origine n'est jamais utilisé
    # comme chemin (pas de traversée de répertoire possible).
    relative_path = f"{property_id}/{uuid.uuid4().hex}{extension}"
    target = UPLOAD_ROOT / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)

    doc = await crud_property_document.create(
        db, property_id=property_id, uploaded_by_id=current_user.id,
        doc_type=doc_type[:40], file_name=original_name[:255],
        storage_path=relative_path, content_type=file.content_type,
        size_bytes=len(content),
    )
    return _to_document_response(doc)


async def list_documents(
    db: AsyncSession, property_id: uuid.UUID, current_user
) -> List[schemas.DocumentResponse]:
    prop = await crud_property.get(db, property_id)
    if not prop:
        raise _not_found("Bien")
    _require_owner_or_admin(current_user, prop.owner_id)
    docs = await crud_property_document.get_for_property(db, property_id)
    return [_to_document_response(d) for d in docs]


async def get_document_file(
    db: AsyncSession, property_id: uuid.UUID, document_id: uuid.UUID, current_user
):
    """Renvoie (chemin, nom d'origine, type MIME) après contrôle d'accès."""
    prop = await crud_property.get(db, property_id)
    doc = await crud_property_document.get(db, document_id)
    if not prop or not doc or doc.property_id != property_id:
        raise _not_found("Document")
    _require_owner_or_admin(current_user, prop.owner_id)
    path = _resolve_storage_path(doc.storage_path)
    if not path.is_file():
        raise _not_found("Document")
    return path, doc.file_name, doc.content_type or "application/octet-stream"


# ===========================================================================
# VISITES
# ===========================================================================
async def create_visit(
    db: AsyncSession, current_user, visit_in: schemas.VisitCreate
) -> schemas.VisitResponse:
    prop = await crud_property.get(db, visit_in.property_id)
    if not prop or prop.status != "publie":
        raise _not_found("Bien")
    scheduled = visit_in.scheduled_at
    if scheduled.tzinfo is not None:
        scheduled = scheduled.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        visit_in = visit_in.model_copy(update={"scheduled_at": scheduled})
    if scheduled < datetime.datetime.utcnow():
        raise HTTPException(
            status_code=400, detail="Choisissez une date de visite à venir."
        )
    visit = await crud_visit.create(db, requester_id=current_user.id, visit_in=visit_in)
    visit = await crud_visit.get(db, visit.id)
    return _to_visit_response(visit)


async def list_visits(db: AsyncSession, current_user) -> List[schemas.VisitResponse]:
    """Acheteur : ses demandes. Collaborateur : aussi celles reçues sur ses biens."""
    visits = {v.id: v for v in await crud_visit.get_for_requester(db, current_user.id)}
    if _is_collaborator(current_user):
        for v in await crud_visit.get_for_owner(db, current_user.id):
            visits.setdefault(v.id, v)
    ordered = sorted(visits.values(), key=lambda v: v.scheduled_at, reverse=True)
    return [_to_visit_response(v) for v in ordered]


async def update_visit_status(
    db: AsyncSession, visit_id: uuid.UUID, current_user, new_status: str
) -> schemas.VisitResponse:
    visit = await crud_visit.get(db, visit_id)
    if not visit:
        raise _not_found("Visite")
    is_requester = visit.requester_id == current_user.id
    is_owner = visit.property is not None and visit.property.owner_id == current_user.id
    if _is_admin(current_user) or is_owner:
        pass  # le collaborateur confirme, clôt ou annule
    elif is_requester and new_status == "annulee":
        pass  # l'acheteur peut seulement annuler sa demande
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Vous ne pouvez pas modifier cette visite.",
        )
    visit.status = new_status
    await crud_visit.save(db, visit)
    return _to_visit_response(await crud_visit.get(db, visit_id))


# ===========================================================================
# ESPACE COLLABORATEUR
# ===========================================================================
async def get_dashboard(db: AsyncSession, current_user) -> schemas.DashboardResponse:
    _require_collaborator(current_user)
    dossiers = await crud_dossier.get_for_collaborator(db, current_user.id)
    return schemas.DashboardResponse(
        published_count=await crud_property.count_by_status(
            db, owner_id=current_user.id, status="publie"
        ),
        pending_count=await crud_property.count_by_status(
            db, owner_id=current_user.id, status="en_verification"
        ),
        visits_count=await crud_visit.count_for_owner(db, current_user.id),
        active_dossiers=sum(1 for d in dossiers if d.stage not in ("vendu", "abandonne")),
        commission_estimated=sum(
            d.commission_amount for d in dossiers
            if d.commission_status == "estimee" and d.stage != "abandonne"
        ),
        commission_validated=sum(
            d.commission_amount for d in dossiers
            if d.commission_status in ("validee", "payee")
        ),
    )


async def list_my_properties(db: AsyncSession, current_user) -> List[schemas.PropertyResponse]:
    _require_collaborator(current_user)
    props = await crud_property.search(
        db, status=None, owner_id=current_user.id, limit=200
    )
    return await _build_property_responses(db, props, current_user.id)


async def list_dossiers(db: AsyncSession, current_user) -> List[schemas.DossierResponse]:
    _require_collaborator(current_user)
    dossiers = await crud_dossier.get_for_collaborator(db, current_user.id)
    return [_to_dossier_response(d) for d in dossiers]


async def create_dossier(
    db: AsyncSession, current_user, dossier_in: schemas.DossierCreate
) -> schemas.DossierResponse:
    _require_collaborator(current_user)
    prop = await crud_property.get(db, dossier_in.property_id)
    if not prop or prop.status != "publie":
        raise _not_found("Bien")
    dossier = await crud_dossier.create(
        db, collaborator_id=current_user.id, dossier_in=dossier_in,
        commission_amount=round(prop.price * DEFAULT_COMMISSION_RATE),
    )
    return _to_dossier_response(await crud_dossier.get(db, dossier.id))


async def update_dossier_stage(
    db: AsyncSession, dossier_id: uuid.UUID, current_user, stage: str
) -> schemas.DossierResponse:
    dossier = await crud_dossier.get(db, dossier_id)
    if not dossier:
        raise _not_found("Dossier")
    _require_owner_or_admin(current_user, dossier.collaborator_id)
    if dossier.stage == "vendu" and not _is_admin(current_user):
        raise HTTPException(
            status_code=400, detail="Un dossier vendu ne peut plus être modifié."
        )
    dossier.stage = stage
    await crud_dossier.save(db, dossier)
    # La vente actée retire le bien du catalogue.
    if stage == "vendu":
        prop = await crud_property.get(db, dossier.property_id)
        if prop and prop.status == "publie":
            prop.status = "vendu"
            await crud_property.save(db, prop)
    return _to_dossier_response(await crud_dossier.get(db, dossier_id))


# ===========================================================================
# ADMINISTRATION
# ===========================================================================
async def admin_list_pending_properties(
    db: AsyncSession, current_user
) -> List[schemas.PropertyResponse]:
    _require_admin(current_user)
    props = await crud_property.search(db, status="en_verification", limit=200)
    return await _build_property_responses(db, props, current_user.id)


async def admin_decide_property(
    db: AsyncSession, property_id: uuid.UUID, current_user,
    decision: schemas.VerificationDecision,
) -> schemas.PropertyResponse:
    _require_admin(current_user)
    prop = await crud_property.get(db, property_id)
    if not prop:
        raise _not_found("Bien")
    prop.status = decision.status
    prop.legal_status = decision.legal_status
    prop.verification_note = decision.note
    prop.verified_by_id = current_user.id
    prop.verified_at = (
        datetime.datetime.utcnow() if decision.legal_status == "verifie" else None
    )
    await crud_property.save(db, prop)
    prop = await crud_property.get(db, property_id)
    return (await _build_property_responses(db, [prop], current_user.id))[0]


async def admin_update_commission(
    db: AsyncSession, dossier_id: uuid.UUID, current_user,
    payload: schemas.CommissionUpdate,
) -> schemas.DossierResponse:
    _require_admin(current_user)
    dossier = await crud_dossier.get(db, dossier_id)
    if not dossier:
        raise _not_found("Dossier")
    if dossier.stage != "vendu":
        raise HTTPException(
            status_code=400,
            detail="La commission se valide une fois le dossier au stade « vendu ».",
        )
    dossier.commission_status = payload.commission_status
    if payload.commission_amount is not None:
        dossier.commission_amount = payload.commission_amount
    await crud_dossier.save(db, dossier)
    return _to_dossier_response(await crud_dossier.get(db, dossier_id))


async def _admin_user_response(db: AsyncSession, user) -> schemas.AdminUserResponse:
    profile = await crud_collaborator_profile.get_by_user(db, user.id)
    return schemas.AdminUserResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=_full_name(user),
        role=user.role.name if user.role else None,
        is_active=bool(user.is_active),
        is_certified=bool(profile and profile.is_certified),
    )


async def admin_list_users(db: AsyncSession, current_user) -> List[schemas.AdminUserResponse]:
    _require_admin(current_user)
    result = await db.execute(
        select(User).options(selectinload(User.role)).order_by(User.created_at.desc())
    )
    users = list(result.scalars().all())
    profiles = await crud_collaborator_profile.get_map(db, [u.id for u in users])
    return [
        schemas.AdminUserResponse(
            id=u.id, username=u.username, email=u.email, full_name=_full_name(u),
            role=u.role.name if u.role else None, is_active=bool(u.is_active),
            is_certified=bool(profiles.get(u.id) and profiles[u.id].is_certified),
        )
        for u in users
    ]


async def _get_user_with_role(db: AsyncSession, user_id: uuid.UUID) -> Optional[User]:
    result = await db.execute(
        select(User).options(selectinload(User.role)).filter(User.id == user_id)
    )
    return result.scalars().first()


async def admin_change_user_role(
    db: AsyncSession, user_id: uuid.UUID, current_user, role_name: str
) -> schemas.AdminUserResponse:
    _require_admin(current_user)
    user = await _get_user_with_role(db, user_id)
    if not user:
        raise _not_found("Utilisateur")
    result = await db.execute(select(Role).filter(Role.name == role_name))
    role = result.scalars().first()
    if not role:
        raise HTTPException(status_code=400, detail=f"Rôle inconnu : {role_name}.")
    user.role_id = role.id
    await db.commit()
    user = await _get_user_with_role(db, user_id)
    return await _admin_user_response(db, user)


async def admin_set_certification(
    db: AsyncSession, user_id: uuid.UUID, current_user,
    payload: schemas.CertificationUpdate,
) -> schemas.AdminUserResponse:
    _require_admin(current_user)
    user = await _get_user_with_role(db, user_id)
    if not user:
        raise _not_found("Utilisateur")
    if (user.role.name.lower() if user.role else "") not in COLLABORATOR_ROLES:
        raise HTTPException(
            status_code=400,
            detail="Seul un collaborateur ou un agent terrain peut être certifié.",
        )
    await crud_collaborator_profile.upsert(
        db, user_id=user_id, is_certified=payload.is_certified,
        whatsapp_phone=payload.whatsapp_phone, zone=payload.zone,
    )
    return await _admin_user_response(db, user)


# ===========================================================================
# SIGNALEMENTS
# ===========================================================================
def _to_report_response(report) -> schemas.ReportResponse:
    return schemas.ReportResponse(
        id=report.id, property_id=report.property_id,
        property_title=report.property.title if report.property else "",
        reason=report.reason, details=report.details, status=report.status,
        resolution_note=report.resolution_note,
        reporter_name=_full_name(report.reporter) if report.reporter else None,
        created_at=report.created_at,
    )


async def report_property(
    db: AsyncSession, property_id: uuid.UUID, current_user, report_in: schemas.ReportCreate
) -> schemas.ReportResponse:
    prop = await crud_property.get(db, property_id)
    if not prop or prop.status != "publie":
        raise _not_found("Bien")
    # Un seul signalement ouvert par personne et par annonce.
    existing = await crud_property_report.get_open_by_reporter(
        db, property_id=property_id, reporter_id=current_user.id
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Vous avez déjà signalé cette annonce : notre équipe la traite.",
        )
    report = await crud_property_report.create(
        db, property_id=property_id, reporter_id=current_user.id, report_in=report_in
    )
    report = await crud_property_report.get(db, report.id)
    return _to_report_response(report)


async def admin_list_reports(
    db: AsyncSession, current_user, status_filter: Optional[str] = "ouvert"
) -> List[schemas.ReportResponse]:
    _require_admin(current_user)
    reports = await crud_property_report.get_all(db, status=status_filter)
    return [_to_report_response(r) for r in reports]


async def admin_resolve_report(
    db: AsyncSession, report_id: uuid.UUID, current_user, decision: schemas.ReportResolution
) -> schemas.ReportResponse:
    _require_admin(current_user)
    report = await crud_property_report.get(db, report_id)
    if not report:
        raise _not_found("Signalement")
    report.status = decision.status
    report.resolution_note = decision.resolution_note
    report.resolved_at = datetime.datetime.utcnow()
    if decision.unpublish and report.property and report.property.status == "publie":
        # Retrait immédiat du catalogue, avec le motif visible par l'annonceur.
        report.property.status = "rejete"
        report.property.verification_note = (
            decision.resolution_note or "Annonce retirée à la suite d'un signalement."
        )
    report = await crud_property_report.save(db, report)
    return _to_report_response(report)


# ===========================================================================
# ABONNEMENTS (modèle économique)
# ===========================================================================
# Grille INDICATIVE : hypothèse de travail à valider avant le lancement.
PLANS = {
    "starter": schemas.PlanResponse(
        code="starter", name="Starter", price_monthly=10_000, max_active_listings=5,
        description="Pour un apporteur d'affaires indépendant : jusqu'à 5 annonces actives.",
    ),
    "pro": schemas.PlanResponse(
        code="pro", name="Pro", price_monthly=20_000, max_active_listings=20,
        description="Pour une petite agence : jusqu'à 20 annonces actives.",
    ),
    "agence": schemas.PlanResponse(
        code="agence", name="Agence", price_monthly=50_000, max_active_listings=None,
        description="Pour un promoteur ou une agence établie : annonces illimitées.",
    ),
}
SUBSCRIPTION_SLA_HOURS = 48


def _enforce_subscription() -> bool:
    """Activé par `ESTORA_ENFORCE_SUBSCRIPTION=true` une fois les tarifs validés."""
    return os.getenv("ESTORA_ENFORCE_SUBSCRIPTION", "false").strip().lower() in ("1", "true", "yes")


def _to_subscription_response(sub) -> schemas.SubscriptionResponse:
    now = datetime.datetime.utcnow()
    overdue = (
        sub.status == "en_attente"
        and (now - sub.requested_at).total_seconds() > SUBSCRIPTION_SLA_HOURS * 3600
    )
    current_status = sub.status
    if sub.status == "active" and sub.expires_at and sub.expires_at < now:
        current_status = "expiree"
    return schemas.SubscriptionResponse(
        id=sub.id, plan=sub.plan, status=current_status, amount=sub.amount,
        payment_reference=sub.payment_reference, requested_at=sub.requested_at,
        activated_at=sub.activated_at, expires_at=sub.expires_at,
        is_overdue=overdue, admin_note=sub.admin_note,
        subscriber_name=_full_name(sub.user) if sub.user else None,
    )


async def _active_subscription(db: AsyncSession, user_id: uuid.UUID):
    now = datetime.datetime.utcnow()
    for sub in await crud_subscription.get_for_user(db, user_id):
        if sub.status == "active" and (sub.expires_at is None or sub.expires_at >= now):
            return sub
    return None


async def _check_listing_quota(db: AsyncSession, current_user) -> None:
    """Refuse une nouvelle annonce si l'abonnement ne la couvre pas."""
    if not _enforce_subscription() or _is_admin(current_user):
        return
    sub = await _active_subscription(db, current_user.id)
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Un abonnement actif est nécessaire pour publier un bien.",
        )
    limit = PLANS[sub.plan].max_active_listings
    if limit is not None and await crud_property.count_live(db, owner_id=current_user.id) >= limit:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=f"Votre formule {PLANS[sub.plan].name} est limitée à {limit} annonces actives.",
        )


def list_plans() -> List[schemas.PlanResponse]:
    return list(PLANS.values())


async def request_subscription(
    db: AsyncSession, current_user, sub_in: schemas.SubscriptionCreate
) -> schemas.SubscriptionResponse:
    _require_collaborator(current_user)
    for sub in await crud_subscription.get_for_user(db, current_user.id):
        if sub.status == "en_attente":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Une demande d'abonnement est déjà en cours de traitement.",
            )
    sub = await crud_subscription.create(
        db, user_id=current_user.id, plan=sub_in.plan,
        amount=PLANS[sub_in.plan].price_monthly,
        payment_reference=sub_in.payment_reference,
    )
    sub = await crud_subscription.get(db, sub.id)
    return _to_subscription_response(sub)


async def list_my_subscriptions(db: AsyncSession, current_user) -> List[schemas.SubscriptionResponse]:
    subs = await crud_subscription.get_for_user(db, current_user.id)
    return [_to_subscription_response(s) for s in subs]


async def admin_list_subscriptions(
    db: AsyncSession, current_user, status_filter: Optional[str] = "en_attente"
) -> List[schemas.SubscriptionResponse]:
    _require_admin(current_user)
    subs = await crud_subscription.get_all(db, status=status_filter)
    return [_to_subscription_response(s) for s in subs]


async def admin_activate_subscription(
    db: AsyncSession, subscription_id: uuid.UUID, current_user,
    decision: schemas.SubscriptionDecision,
) -> schemas.SubscriptionResponse:
    _require_admin(current_user)
    sub = await crud_subscription.get(db, subscription_id)
    if not sub:
        raise _not_found("Abonnement")
    if sub.status != "en_attente":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Seule une demande en attente peut être activée.",
        )
    now = datetime.datetime.utcnow()
    sub.status = "active"
    sub.activated_at = now
    sub.expires_at = now + datetime.timedelta(days=30 * decision.months)
    sub.admin_note = decision.admin_note
    sub = await crud_subscription.save(db, sub)
    return _to_subscription_response(sub)


async def admin_cancel_subscription(
    db: AsyncSession, subscription_id: uuid.UUID, current_user,
    decision: schemas.SubscriptionDecision,
) -> schemas.SubscriptionResponse:
    """Annule une demande ou un abonnement (paiement introuvable, remboursement)."""
    _require_admin(current_user)
    sub = await crud_subscription.get(db, subscription_id)
    if not sub:
        raise _not_found("Abonnement")
    sub.status = "annulee"
    sub.admin_note = decision.admin_note
    sub = await crud_subscription.save(db, sub)
    return _to_subscription_response(sub)
