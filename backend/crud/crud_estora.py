"""Accès aux données du domaine EstoraCI."""
from sqlalchemy import Select, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.enums import PropertyStatus
from backend.models.estora import (
    CollaboratorProfile,
    Dossier,
    Property,
    PropertyDocument,
    PropertyFavorite,
    PropertyReport,
    Subscription,
    Visit,
)


def _like(value: str) -> str:
    """Motif ILIKE avec échappement des jokers saisis par l'utilisateur."""
    escaped = value.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    return f'%{escaped}%'


class PropertyDao:
    def search(
        self,
        *,
        status: str | None = PropertyStatus.PUBLIE.value,
        owner_id: int | None = None,
        kind: str | None = None,
        commune: str | None = None,
        document_type: str | None = None,
        verified_only: bool = False,
        min_price: int | None = None,
        max_price: int | None = None,
        min_surface: int | None = None,
        max_surface: int | None = None,
        q: str | None = None,
        favorites_of: int | None = None,
    ) -> Select:
        stmt = select(Property).order_by(desc(Property.id))
        if status:
            stmt = stmt.where(Property.status == status)
        if owner_id is not None:
            stmt = stmt.where(Property.owner_id == owner_id)
        if kind:
            stmt = stmt.where(Property.kind == kind)
        if commune:
            stmt = stmt.where(Property.commune.ilike(_like(commune), escape='\\'))
        if document_type:
            stmt = stmt.where(Property.document_type == document_type)
        if verified_only:
            stmt = stmt.where(Property.legal_status == 'verifie')
        if min_price is not None:
            stmt = stmt.where(Property.price >= min_price)
        if max_price is not None:
            stmt = stmt.where(Property.price <= max_price)
        if min_surface is not None:
            stmt = stmt.where(Property.surface_m2 >= min_surface)
        if max_surface is not None:
            stmt = stmt.where(Property.surface_m2 <= max_surface)
        if q and q.strip():
            pattern = _like(q)
            stmt = stmt.where(or_(
                Property.title.ilike(pattern, escape='\\'),
                Property.commune.ilike(pattern, escape='\\'),
                Property.quartier.ilike(pattern, escape='\\'),
            ))
        if favorites_of is not None:
            stmt = stmt.join(PropertyFavorite, PropertyFavorite.property_id == Property.id).where(
                PropertyFavorite.user_id == favorites_of
            )
        return stmt

    async def get(self, db: AsyncSession, pk: int) -> Property | None:
        return (await db.execute(select(Property).where(Property.id == pk))).scalars().first()

    async def count_by_status(self, db: AsyncSession, owner_id: int) -> dict[str, int]:
        rows = await db.execute(
            select(Property.status, func.count(Property.id)).where(Property.owner_id == owner_id).group_by(Property.status)
        )
        return {status: count for status, count in rows.all()}

    async def count_live(self, db: AsyncSession, owner_id: int) -> int:
        """Annonces qui occupent une place d'abonnement (publiées ou en vérification)."""
        return int(await db.scalar(
            select(func.count(Property.id)).where(
                Property.owner_id == owner_id,
                Property.status.in_((PropertyStatus.PUBLIE.value, PropertyStatus.EN_VERIFICATION.value)),
            )
        ) or 0)


class FavoriteDao:
    async def ids_for_user(self, db: AsyncSession, user_id: int, property_ids: list[int]) -> set[int]:
        if not property_ids:
            return set()
        rows = await db.execute(
            select(PropertyFavorite.property_id).where(
                PropertyFavorite.user_id == user_id, PropertyFavorite.property_id.in_(property_ids)
            )
        )
        return set(rows.scalars().all())

    async def get(self, db: AsyncSession, user_id: int, property_id: int) -> PropertyFavorite | None:
        return (await db.execute(
            select(PropertyFavorite).where(
                PropertyFavorite.user_id == user_id, PropertyFavorite.property_id == property_id
            )
        )).scalars().first()


class ProfileDao:
    async def get(self, db: AsyncSession, user_id: int) -> CollaboratorProfile | None:
        return (await db.execute(
            select(CollaboratorProfile).where(CollaboratorProfile.user_id == user_id)
        )).scalars().first()

    async def get_map(self, db: AsyncSession, user_ids: list[int]) -> dict[int, CollaboratorProfile]:
        if not user_ids:
            return {}
        rows = await db.execute(select(CollaboratorProfile).where(CollaboratorProfile.user_id.in_(user_ids)))
        return {p.user_id: p for p in rows.scalars().all()}

    async def get_or_create(self, db: AsyncSession, user_id: int) -> CollaboratorProfile:
        profile = await self.get(db, user_id)
        if profile is None:
            profile = CollaboratorProfile(user_id=user_id)
            db.add(profile)
            await db.flush()
        return profile


class DocumentDao:
    async def get(self, db: AsyncSession, pk: int) -> PropertyDocument | None:
        return (await db.execute(select(PropertyDocument).where(PropertyDocument.id == pk))).scalars().first()


class VisitDao:
    def for_buyer(self, buyer_id: int) -> Select:
        return select(Visit).where(Visit.buyer_id == buyer_id).order_by(desc(Visit.scheduled_at))

    def for_owner(self, owner_id: int) -> Select:
        return (
            select(Visit).join(Property, Property.id == Visit.property_id)
            .where(Property.owner_id == owner_id).order_by(desc(Visit.scheduled_at))
        )

    async def get(self, db: AsyncSession, pk: int) -> Visit | None:
        return (await db.execute(select(Visit).where(Visit.id == pk))).scalars().first()

    async def has_open(self, db: AsyncSession, property_id: int, buyer_id: int) -> bool:
        return bool(await db.scalar(
            select(func.count(Visit.id)).where(
                Visit.property_id == property_id, Visit.buyer_id == buyer_id,
                Visit.status.in_(('demandee', 'confirmee')),
            )
        ))

    async def count_open_for_owner(self, db: AsyncSession, owner_id: int) -> int:
        return int(await db.scalar(
            select(func.count(Visit.id)).join(Property, Property.id == Visit.property_id).where(
                Property.owner_id == owner_id, Visit.status.in_(('demandee', 'confirmee'))
            )
        ) or 0)


class DossierDao:
    def for_collaborator(self, collaborator_id: int) -> Select:
        return select(Dossier).where(Dossier.collaborator_id == collaborator_id).order_by(desc(Dossier.id))

    async def count_by_stage(self, db: AsyncSession, collaborator_id: int) -> dict[str, int]:
        rows = await db.execute(
            select(Dossier.stage, func.count(Dossier.id))
            .where(Dossier.collaborator_id == collaborator_id)
            .group_by(Dossier.stage)
        )
        return {stage: count for stage, count in rows.all()}

    async def get(self, db: AsyncSession, pk: int) -> Dossier | None:
        return (await db.execute(select(Dossier).where(Dossier.id == pk))).scalars().first()

    async def commission_totals(self, db: AsyncSession, collaborator_id: int) -> dict[str, int]:
        rows = await db.execute(
            select(Dossier.commission_status, func.coalesce(func.sum(Dossier.commission_amount), 0))
            .where(Dossier.collaborator_id == collaborator_id, Dossier.stage != 'abandonne')
            .group_by(Dossier.commission_status)
        )
        return {status: int(total) for status, total in rows.all()}

    async def sales_count_map(self, db: AsyncSession, collaborator_ids: list[int]) -> dict[int, int]:
        if not collaborator_ids:
            return {}
        rows = await db.execute(
            select(Dossier.collaborator_id, func.count(Dossier.id))
            .where(Dossier.collaborator_id.in_(collaborator_ids), Dossier.stage == 'vendu')
            .group_by(Dossier.collaborator_id)
        )
        return {cid: count for cid, count in rows.all()}


class ReportDao:
    def get_list(self, status: str | None = None) -> Select:
        stmt = select(PropertyReport).order_by(desc(PropertyReport.id))
        if status:
            stmt = stmt.where(PropertyReport.status == status)
        return stmt

    async def get(self, db: AsyncSession, pk: int) -> PropertyReport | None:
        return (await db.execute(select(PropertyReport).where(PropertyReport.id == pk))).scalars().first()

    async def get_open(self, db: AsyncSession, property_id: int, reporter_id: int) -> PropertyReport | None:
        return (await db.execute(
            select(PropertyReport).where(
                PropertyReport.property_id == property_id,
                PropertyReport.reporter_id == reporter_id,
                PropertyReport.status == 'ouvert',
            )
        )).scalars().first()


class SubscriptionDao:
    def get_list(self, status: str | None = None) -> Select:
        # Les plus anciennes d'abord : ce sont elles qui risquent de dépasser le délai.
        stmt = select(Subscription).order_by(Subscription.id)
        if status:
            stmt = stmt.where(Subscription.status == status)
        return stmt

    async def for_user(self, db: AsyncSession, user_id: int) -> list[Subscription]:
        rows = await db.execute(
            select(Subscription).where(Subscription.user_id == user_id).order_by(desc(Subscription.id))
        )
        return list(rows.scalars().all())

    async def get(self, db: AsyncSession, pk: int) -> Subscription | None:
        return (await db.execute(select(Subscription).where(Subscription.id == pk))).scalars().first()


property_dao = PropertyDao()
favorite_dao = FavoriteDao()
profile_dao = ProfileDao()
document_dao = DocumentDao()
visit_dao = VisitDao()
dossier_dao = DossierDao()
report_dao = ReportDao()
subscription_dao = SubscriptionDao()
