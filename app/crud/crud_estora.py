# app/crud/crud_estora.py
"""
Couche CRUD du domaine « EstoraCI » (accès base de données).

Conventions (identiques à `crud_faith.py`) :
- Une classe `CRUDXxx` par entité, méthodes ASYNCHRONES (`AsyncSession`).
- Requêtes via `select(...)` puis `await db.execute(...)`.
- Aucune règle métier ni permission ici : c'est le rôle de la couche service.
- Une instance prête à l'emploi est exposée en bas du fichier.
"""
import uuid
from typing import Dict, Iterable, List, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.estora import (
    CollaboratorProfile, Dossier, Property, PropertyDocument, PropertyFavorite,
    PropertyReport, Subscription, Visit,
)
from app.schemas import estora as schemas


def _apply_update(db_obj, update_in) -> None:
    """Applique une mise à jour partielle : seuls les champs fournis sont modifiés."""
    for field, value in update_in.model_dump(exclude_unset=True).items():
        setattr(db_obj, field, value)


# ---------------------------------------------------------------------------
# BIENS
# ---------------------------------------------------------------------------
class CRUDProperty:
    async def create(
        self, db: AsyncSession, *, owner_id: uuid.UUID,
        property_in: schemas.PropertyCreate, legal_status: str, status: str,
    ) -> Property:
        db_property = Property(
            owner_id=owner_id,
            title=property_in.title,
            description=property_in.description,
            kind=property_in.kind,
            price=property_in.price,
            area_m2=property_in.area_m2,
            commune=property_in.commune,
            quartier=property_in.quartier,
            bedrooms=property_in.bedrooms,
            document_type=property_in.document_type,
            features=list(property_in.features),
            photos=[],
            legal_status=legal_status,
            status=status,
        )
        db.add(db_property)
        await db.commit()
        await db.refresh(db_property)
        return db_property

    async def get(self, db: AsyncSession, property_id: uuid.UUID) -> Optional[Property]:
        result = await db.execute(select(Property).filter(Property.id == property_id))
        return result.scalars().first()

    async def search(
        self,
        db: AsyncSession,
        *,
        status: Optional[str] = "publie",
        kind: Optional[str] = None,
        commune: Optional[str] = None,
        document_type: Optional[str] = None,
        legal_status: Optional[str] = None,
        q: Optional[str] = None,
        min_price: Optional[int] = None,
        max_price: Optional[int] = None,
        owner_id: Optional[uuid.UUID] = None,
        favorite_of: Optional[uuid.UUID] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> List[Property]:
        query = select(Property).order_by(Property.created_at.desc())
        if status is not None:
            query = query.filter(Property.status == status)
        if kind:
            query = query.filter(Property.kind == kind)
        if commune:
            query = query.filter(Property.commune.ilike(commune))
        if document_type:
            query = query.filter(Property.document_type == document_type)
        if legal_status:
            query = query.filter(Property.legal_status == legal_status)
        if min_price is not None:
            query = query.filter(Property.price >= min_price)
        if max_price is not None:
            query = query.filter(Property.price <= max_price)
        if owner_id is not None:
            query = query.filter(Property.owner_id == owner_id)
        if favorite_of is not None:
            query = query.join(
                PropertyFavorite, PropertyFavorite.property_id == Property.id
            ).filter(PropertyFavorite.user_id == favorite_of)
        if q:
            # `%` et `_` saisis par l'utilisateur sont neutralisés (pas de joker).
            term = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{term}%"
            query = query.filter(or_(
                Property.title.ilike(pattern, escape="\\"),
                Property.commune.ilike(pattern, escape="\\"),
                Property.quartier.ilike(pattern, escape="\\"),
            ))
        result = await db.execute(query.offset(skip).limit(limit))
        return list(result.scalars().unique().all())

    async def update(
        self, db: AsyncSession, db_property: Property, property_in: schemas.PropertyUpdate
    ) -> Property:
        _apply_update(db_property, property_in)
        await db.commit()
        await db.refresh(db_property)
        return db_property

    async def save(self, db: AsyncSession, db_property: Property) -> Property:
        await db.commit()
        await db.refresh(db_property)
        return db_property

    async def remove(self, db: AsyncSession, db_property: Property) -> None:
        await db.delete(db_property)
        await db.commit()

    async def count_live(self, db: AsyncSession, *, owner_id: uuid.UUID) -> int:
        """Annonces qui occupent une place d'abonnement (publiées ou en vérification)."""
        result = await db.execute(
            select(func.count(Property.id)).filter(
                Property.owner_id == owner_id,
                Property.status.in_(("publie", "en_verification")),
            )
        )
        return int(result.scalar() or 0)

    async def count_by_status(
        self, db: AsyncSession, *, owner_id: uuid.UUID, status: str
    ) -> int:
        result = await db.execute(
            select(func.count(Property.id)).filter(
                Property.owner_id == owner_id, Property.status == status
            )
        )
        return int(result.scalar() or 0)


class CRUDPropertyDocument:
    async def create(
        self, db: AsyncSession, *, property_id: uuid.UUID, uploaded_by_id: uuid.UUID,
        doc_type: str, file_name: str, storage_path: str,
        content_type: Optional[str], size_bytes: int,
    ) -> PropertyDocument:
        db_doc = PropertyDocument(
            property_id=property_id, uploaded_by_id=uploaded_by_id,
            doc_type=doc_type, file_name=file_name, storage_path=storage_path,
            content_type=content_type, size_bytes=size_bytes,
        )
        db.add(db_doc)
        await db.commit()
        await db.refresh(db_doc)
        return db_doc

    async def get(self, db: AsyncSession, document_id: uuid.UUID) -> Optional[PropertyDocument]:
        result = await db.execute(
            select(PropertyDocument).filter(PropertyDocument.id == document_id)
        )
        return result.scalars().first()

    async def get_for_property(
        self, db: AsyncSession, property_id: uuid.UUID
    ) -> List[PropertyDocument]:
        result = await db.execute(
            select(PropertyDocument)
            .filter(PropertyDocument.property_id == property_id)
            .order_by(PropertyDocument.created_at.asc())
        )
        return list(result.scalars().all())

    async def remove(self, db: AsyncSession, db_doc: PropertyDocument) -> None:
        await db.delete(db_doc)
        await db.commit()


class CRUDPropertyFavorite:
    async def get(
        self, db: AsyncSession, *, user_id: uuid.UUID, property_id: uuid.UUID
    ) -> Optional[PropertyFavorite]:
        result = await db.execute(
            select(PropertyFavorite).filter(
                PropertyFavorite.user_id == user_id,
                PropertyFavorite.property_id == property_id,
            )
        )
        return result.scalars().first()

    async def create(
        self, db: AsyncSession, *, user_id: uuid.UUID, property_id: uuid.UUID
    ) -> PropertyFavorite:
        db_fav = PropertyFavorite(user_id=user_id, property_id=property_id)
        db.add(db_fav)
        await db.commit()
        return db_fav

    async def remove(self, db: AsyncSession, db_fav: PropertyFavorite) -> None:
        await db.delete(db_fav)
        await db.commit()


# ---------------------------------------------------------------------------
# COLLABORATEURS
# ---------------------------------------------------------------------------
class CRUDCollaboratorProfile:
    async def get_by_user(
        self, db: AsyncSession, user_id: uuid.UUID
    ) -> Optional[CollaboratorProfile]:
        result = await db.execute(
            select(CollaboratorProfile).filter(CollaboratorProfile.user_id == user_id)
        )
        return result.scalars().first()

    async def get_map(
        self, db: AsyncSession, user_ids: Iterable[uuid.UUID]
    ) -> Dict[uuid.UUID, CollaboratorProfile]:
        ids = list(set(user_ids))
        if not ids:
            return {}
        result = await db.execute(
            select(CollaboratorProfile).filter(CollaboratorProfile.user_id.in_(ids))
        )
        return {p.user_id: p for p in result.scalars().all()}

    async def upsert(
        self, db: AsyncSession, *, user_id: uuid.UUID, is_certified: bool,
        whatsapp_phone: Optional[str] = None, zone: Optional[str] = None,
    ) -> CollaboratorProfile:
        profile = await self.get_by_user(db, user_id)
        if profile is None:
            profile = CollaboratorProfile(user_id=user_id)
            db.add(profile)
        profile.is_certified = is_certified
        if whatsapp_phone is not None:
            profile.whatsapp_phone = whatsapp_phone
        if zone is not None:
            profile.zone = zone
        await db.commit()
        await db.refresh(profile)
        return profile


# ---------------------------------------------------------------------------
# VISITES
# ---------------------------------------------------------------------------
class CRUDVisit:
    async def create(
        self, db: AsyncSession, *, requester_id: uuid.UUID, visit_in: schemas.VisitCreate
    ) -> Visit:
        db_visit = Visit(
            property_id=visit_in.property_id,
            requester_id=requester_id,
            mode=visit_in.mode,
            # Stockage en UTC « naïf » (colonne DateTime sans fuseau).
            scheduled_at=visit_in.scheduled_at.replace(tzinfo=None),
            note=visit_in.note,
        )
        db.add(db_visit)
        await db.commit()
        await db.refresh(db_visit)
        return db_visit

    async def get(self, db: AsyncSession, visit_id: uuid.UUID) -> Optional[Visit]:
        result = await db.execute(select(Visit).filter(Visit.id == visit_id))
        return result.scalars().first()

    async def get_for_requester(self, db: AsyncSession, user_id: uuid.UUID) -> List[Visit]:
        result = await db.execute(
            select(Visit).filter(Visit.requester_id == user_id)
            .order_by(Visit.scheduled_at.desc())
        )
        return list(result.scalars().all())

    async def get_for_owner(self, db: AsyncSession, owner_id: uuid.UUID) -> List[Visit]:
        """Visites demandées sur les biens publiés par ce collaborateur."""
        result = await db.execute(
            select(Visit)
            .join(Property, Property.id == Visit.property_id)
            .filter(Property.owner_id == owner_id)
            .order_by(Visit.scheduled_at.desc())
        )
        return list(result.scalars().all())

    async def count_for_owner(self, db: AsyncSession, owner_id: uuid.UUID) -> int:
        result = await db.execute(
            select(func.count(Visit.id))
            .join(Property, Property.id == Visit.property_id)
            .filter(Property.owner_id == owner_id, Visit.status != "annulee")
        )
        return int(result.scalar() or 0)

    async def save(self, db: AsyncSession, db_visit: Visit) -> Visit:
        await db.commit()
        await db.refresh(db_visit)
        return db_visit


# ---------------------------------------------------------------------------
# DOSSIERS & COMMISSIONS
# ---------------------------------------------------------------------------
class CRUDDossier:
    async def create(
        self, db: AsyncSession, *, collaborator_id: uuid.UUID,
        dossier_in: schemas.DossierCreate, commission_amount: int,
    ) -> Dossier:
        db_dossier = Dossier(
            collaborator_id=collaborator_id,
            property_id=dossier_in.property_id,
            client_name=dossier_in.client_name,
            client_phone=dossier_in.client_phone,
            commission_amount=commission_amount,
        )
        db.add(db_dossier)
        await db.commit()
        await db.refresh(db_dossier)
        return db_dossier

    async def get(self, db: AsyncSession, dossier_id: uuid.UUID) -> Optional[Dossier]:
        result = await db.execute(select(Dossier).filter(Dossier.id == dossier_id))
        return result.scalars().first()

    async def get_for_collaborator(
        self, db: AsyncSession, collaborator_id: uuid.UUID
    ) -> List[Dossier]:
        result = await db.execute(
            select(Dossier).filter(Dossier.collaborator_id == collaborator_id)
            .order_by(Dossier.updated_at.desc())
        )
        return list(result.scalars().all())

    async def sales_count_map(
        self, db: AsyncSession, user_ids: Iterable[uuid.UUID]
    ) -> Dict[uuid.UUID, int]:
        """Nombre de ventes conclues par collaborateur (dossiers au stade `vendu`)."""
        ids = list(set(user_ids))
        if not ids:
            return {}
        result = await db.execute(
            select(Dossier.collaborator_id, func.count(Dossier.id))
            .filter(Dossier.collaborator_id.in_(ids), Dossier.stage == "vendu")
            .group_by(Dossier.collaborator_id)
        )
        return {row[0]: int(row[1]) for row in result.all()}

    async def save(self, db: AsyncSession, db_dossier: Dossier) -> Dossier:
        await db.commit()
        await db.refresh(db_dossier)
        return db_dossier


# ---------------------------------------------------------------------------
# SIGNALEMENTS
# ---------------------------------------------------------------------------
class CRUDPropertyReport:
    async def create(
        self, db: AsyncSession, *, property_id: uuid.UUID, reporter_id: uuid.UUID,
        report_in: schemas.ReportCreate,
    ) -> PropertyReport:
        db_report = PropertyReport(
            property_id=property_id, reporter_id=reporter_id,
            reason=report_in.reason, details=report_in.details,
        )
        db.add(db_report)
        await db.commit()
        await db.refresh(db_report)
        return db_report

    async def get(self, db: AsyncSession, report_id: uuid.UUID) -> Optional[PropertyReport]:
        result = await db.execute(select(PropertyReport).filter(PropertyReport.id == report_id))
        return result.scalars().first()

    async def get_open_by_reporter(
        self, db: AsyncSession, *, property_id: uuid.UUID, reporter_id: uuid.UUID
    ) -> Optional[PropertyReport]:
        result = await db.execute(
            select(PropertyReport).filter(
                PropertyReport.property_id == property_id,
                PropertyReport.reporter_id == reporter_id,
                PropertyReport.status == "ouvert",
            )
        )
        return result.scalars().first()

    async def get_all(
        self, db: AsyncSession, status: Optional[str] = None, limit: int = 200
    ) -> List[PropertyReport]:
        query = select(PropertyReport).order_by(PropertyReport.created_at.desc())
        if status:
            query = query.filter(PropertyReport.status == status)
        result = await db.execute(query.limit(limit))
        return list(result.scalars().all())

    async def save(self, db: AsyncSession, db_report: PropertyReport) -> PropertyReport:
        await db.commit()
        await db.refresh(db_report)
        return db_report


# ---------------------------------------------------------------------------
# ABONNEMENTS
# ---------------------------------------------------------------------------
class CRUDSubscription:
    async def create(
        self, db: AsyncSession, *, user_id: uuid.UUID, plan: str, amount: int,
        payment_reference: Optional[str],
    ) -> Subscription:
        db_sub = Subscription(
            user_id=user_id, plan=plan, amount=amount,
            payment_reference=payment_reference,
        )
        db.add(db_sub)
        await db.commit()
        await db.refresh(db_sub)
        return db_sub

    async def get(self, db: AsyncSession, subscription_id: uuid.UUID) -> Optional[Subscription]:
        result = await db.execute(select(Subscription).filter(Subscription.id == subscription_id))
        return result.scalars().first()

    async def get_for_user(self, db: AsyncSession, user_id: uuid.UUID) -> List[Subscription]:
        result = await db.execute(
            select(Subscription).filter(Subscription.user_id == user_id)
            .order_by(Subscription.requested_at.desc())
        )
        return list(result.scalars().all())

    async def get_all(
        self, db: AsyncSession, status: Optional[str] = None, limit: int = 200
    ) -> List[Subscription]:
        query = select(Subscription).order_by(Subscription.requested_at.asc())
        if status:
            query = query.filter(Subscription.status == status)
        result = await db.execute(query.limit(limit))
        return list(result.scalars().all())

    async def save(self, db: AsyncSession, db_sub: Subscription) -> Subscription:
        await db.commit()
        await db.refresh(db_sub)
        return db_sub


crud_property_report = CRUDPropertyReport()
crud_subscription = CRUDSubscription()
crud_property = CRUDProperty()
crud_property_document = CRUDPropertyDocument()
crud_property_favorite = CRUDPropertyFavorite()
crud_collaborator_profile = CRUDCollaboratorProfile()
crud_visit = CRUDVisit()
crud_dossier = CRUDDossier()
