"""Logique métier EstoraCI.

Règles qui font la promesse du produit :
- seules les annonces ``publie`` sont visibles du public ;
- toute annonce soumise part en vérification, et seul un administrateur peut
  la publier ou déclarer son titre « vérifié », avec un motif écrit ;
- une annonce publiée modifiée par son auteur repasse en vérification ;
- un bien vendu quitte le catalogue ;
- les justificatifs fonciers ne sont lisibles que par le propriétaire de
  l'annonce et l'administration.
"""
from datetime import timedelta

from sqlalchemy import select

from backend.app.client.schema import estora as schema
from backend.app.client.service import storage_service
from backend.common.enums import (
    CommissionStatus,
    DossierStage,
    LegalStatus,
    PropertyStatus,
    ReportStatus,
    SubscriptionStatus,
)
from backend.common.enums import Role as RoleEnum
from backend.common.exception import errors
from backend.common.security.permissions import is_admin, is_collaborator, role_names
from backend.core.conf import settings
from backend.crud.crud_estora import (
    document_dao,
    dossier_dao,
    favorite_dao,
    profile_dao,
    property_dao,
    report_dao,
    subscription_dao,
    visit_dao,
)
from backend.crud.crud_role import role_dao
from backend.crud.crud_user import user_dao
from backend.database.db_postgres import async_db_session
from backend.database.db_redis import redis_client
from backend.models import Role
from backend.models.estora import (
    Dossier,
    Property,
    PropertyDocument,
    PropertyFavorite,
    PropertyReport,
    Subscription,
    Visit,
)
from backend.utils.timezone import timezone

MAX_PHOTOS = 12
_REQUIRED_FIELDS = {'title', 'kind', 'price', 'surface_m2', 'commune', 'document_type', 'features'}
_RESUBMIT_ON_EDIT = {PropertyStatus.PUBLIE.value, PropertyStatus.REJETE.value}
MAX_DOCUMENTS = 10

# Grille INDICATIVE : hypothèse de travail à valider avant le lancement.
PLANS = {
    'essentiel': schema.PlanDetail(
        code='essentiel', name='Essentiel', price_monthly=10_000, max_active_listings=5,
        description="Pour un apporteur d'affaires ou une petite agence : jusqu'à 5 annonces actives.",
    ),
    'pro': schema.PlanDetail(
        code='pro', name='Pro', price_monthly=20_000, max_active_listings=20,
        description="Pour une agence active : jusqu'à 20 annonces actives.",
    ),
    'premium': schema.PlanDetail(
        code='premium', name='Premium', price_monthly=50_000, max_active_listings=None,
        description='Pour un promoteur ou un lotisseur : annonces illimitées.',
    ),
}


def display_name(user) -> str:
    if user is None:
        return 'Collaborateur EstoraCI'
    return (getattr(user, 'full_name', None) or getattr(user, 'pseudo', None) or 'Collaborateur EstoraCI').strip()


def _media_path(key: str) -> str:
    return f'{settings.FASTAPI_API_V1_PATH}/media/{key}'


def _place(prop: Property) -> str:
    return f'{prop.quartier}, {prop.commune}' if prop.quartier else prop.commune


def _can_manage(user, owner_id: int) -> bool:
    return is_admin(user) or user.id == owner_id


async def _property_details(db, props: list[Property], viewer_id: int | None) -> list[schema.GetPropertyDetail]:
    owner_ids = list({p.owner_id for p in props})
    profiles = await profile_dao.get_map(db, owner_ids)
    sales = await dossier_dao.sales_count_map(db, owner_ids)
    favorites = await favorite_dao.ids_for_user(db, viewer_id, [p.id for p in props]) if viewer_id else set()
    result = []
    for p in props:
        profile = profiles.get(p.owner_id)
        owner_phone = getattr(p.owner, 'phone', None)
        if not (owner_phone or '').isdigit():  # compte fictif de démonstration : pas de numéro
            owner_phone = None
        result.append(schema.GetPropertyDetail(
            id=p.id, title=p.title, kind=p.kind, price=p.price, surface_m2=p.surface_m2,
            commune=p.commune, quartier=p.quartier, description=p.description,
            bedrooms=p.bedrooms, bathrooms=p.bathrooms, features=list(p.features or []),
            latitude=p.latitude, longitude=p.longitude, document_type=p.document_type,
            legal_status=p.legal_status, status=p.status,
            price_per_m2=round(p.price / p.surface_m2) if p.surface_m2 else 0,
            photos=[_media_path(k) for k in (p.photos or [])],
            is_favorite=p.id in favorites,
            documents_count=len(p.documents or []),
            # Le motif n'est montré qu'à ceux qui gèrent l'annonce.
            verification_note=p.verification_note if viewer_id and (viewer_id == p.owner_id) else None,
            verified_at=p.verified_at, created_time=p.created_time,
            collaborator=schema.CollaboratorPublic(
                id=p.owner_id, name=display_name(p.owner),
                agency_name=profile.agency_name if profile else None,
                zone=profile.zone if profile else None,
                is_certified=bool(profile and profile.is_certified),
                sales_count=sales.get(p.owner_id, 0),
                whatsapp=(profile.whatsapp if profile and profile.whatsapp else owner_phone),
            ),
        ))
    return result


async def _detail(db, prop: Property, viewer) -> schema.GetPropertyDetail:
    detail = (await _property_details(db, [prop], getattr(viewer, 'id', None)))[0]
    if viewer is not None and is_admin(viewer):
        detail.verification_note = prop.verification_note
    return detail


async def _get_managed(db, pk: int, user) -> Property:
    prop = await property_dao.get(db, pk)
    if prop is None:
        raise errors.NotFoundError(msg='Bien introuvable.')
    if not _can_manage(user, prop.owner_id):
        raise errors.ForbiddenError(msg="Ce bien ne vous appartient pas.")
    return prop


# ---------------------------------------------------------------------------
# Abonnements
# ---------------------------------------------------------------------------
def _subscription_detail(sub: Subscription) -> schema.GetSubscriptionDetail:
    now = timezone.now()
    status = sub.status
    if status == SubscriptionStatus.ACTIVE.value and sub.expires_at and sub.expires_at < now:
        status = SubscriptionStatus.EXPIREE.value
    overdue = (
        sub.status == SubscriptionStatus.EN_ATTENTE.value
        and now - sub.created_time > timedelta(hours=settings.SUBSCRIPTION_SLA_HOURS)
    )
    return schema.GetSubscriptionDetail(
        id=sub.id, plan=sub.plan, status=status, amount=sub.amount,
        payment_reference=sub.payment_reference, requested_at=sub.created_time,
        activated_at=sub.activated_at, expires_at=sub.expires_at, is_overdue=overdue,
        admin_note=sub.admin_note, subscriber_name=display_name(sub.user),
        subscriber_phone=getattr(sub.user, 'phone', None),
    )


async def _active_subscription(db, user_id: int) -> Subscription | None:
    now = timezone.now()
    for sub in await subscription_dao.for_user(db, user_id):
        if sub.status == SubscriptionStatus.ACTIVE.value and (sub.expires_at is None or sub.expires_at >= now):
            return sub
    return None


async def _check_listing_quota(db, user) -> None:
    """Refuse une nouvelle annonce si l'abonnement ne la couvre pas."""
    if not settings.ESTORA_ENFORCE_SUBSCRIPTION or is_admin(user):
        return
    sub = await _active_subscription(db, user.id)
    if sub is None:
        raise errors.ForbiddenError(msg='Un abonnement actif est nécessaire pour publier un bien.')
    limit = PLANS[sub.plan].max_active_listings
    if limit is not None and await property_dao.count_live(db, user.id) >= limit:
        raise errors.ForbiddenError(
            msg=f'Votre formule {PLANS[sub.plan].name} est limitée à {limit} annonces actives.')


class EstoraService:
    # --- Biens ---------------------------------------------------------------
    @staticmethod
    async def get_property(*, pk: int, viewer) -> schema.GetPropertyDetail:
        async with async_db_session() as db:
            prop = await property_dao.get(db, pk)
            visible = prop is not None and (
                prop.status == PropertyStatus.PUBLIE.value
                or (viewer is not None and _can_manage(viewer, prop.owner_id))
            )
            # 404 dans tous les autres cas : ne pas révéler qu'une annonce non publiée existe.
            if not visible:
                raise errors.NotFoundError(msg='Bien introuvable.')
            return await _detail(db, prop, viewer)

    @staticmethod
    async def list_properties(*, viewer, mine: bool = False, **filters) -> list[schema.GetPropertyDetail]:
        async with async_db_session() as db:
            viewer_id = getattr(viewer, 'id', None)
            if mine:
                stmt = property_dao.search(status=None, owner_id=viewer_id)
            else:
                stmt = property_dao.search(**filters)
            props = list((await db.execute(stmt.limit(200))).scalars().all())
            return await _property_details(db, props, viewer_id)

    @staticmethod
    async def create_property(*, user, obj: schema.CreatePropertyParam) -> schema.GetPropertyDetail:
        async with async_db_session.begin() as db:
            await _check_listing_quota(db, user)
            await profile_dao.get_or_create(db, user.id)
            prop = Property(
                owner_id=user.id, title=obj.title.strip(), kind=str(obj.kind), price=obj.price,
                surface_m2=obj.surface_m2, commune=obj.commune.strip(),
                quartier=(obj.quartier or '').strip() or None, description=obj.description,
                bedrooms=obj.bedrooms, bathrooms=obj.bathrooms, features=list(obj.features),
                latitude=obj.latitude, longitude=obj.longitude, document_type=str(obj.document_type),
                # Toute soumission part en vérification, titre « en cours ».
                legal_status=LegalStatus.EN_COURS.value, status=PropertyStatus.EN_VERIFICATION.value,
            )
            db.add(prop)
            await db.flush()
            await db.refresh(prop)
            return await _detail(db, prop, user)

    @staticmethod
    async def update_property(*, pk: int, user, obj: schema.UpdatePropertyParam) -> schema.GetPropertyDetail:
        async with async_db_session.begin() as db:
            prop = await _get_managed(db, pk, user)
            if prop.status == PropertyStatus.VENDU.value and not is_admin(user):
                raise errors.ForbiddenError(msg='Un bien vendu ne peut plus être modifié.')
            for field, value in obj.model_dump(exclude_unset=True).items():
                # Un champ obligatoire envoyé à null est ignoré plutôt que d'effacer la valeur.
                if value is None and field in _REQUIRED_FIELDS:
                    continue
                setattr(prop, field, getattr(value, 'value', value))
            # Le prix, la surface ou le titre affichés doivent rester ceux contrôlés :
            # une annonce publiée modifiée repasse en vérification, et corriger une
            # annonce rejetée la soumet de nouveau.
            if prop.status in _RESUBMIT_ON_EDIT and not is_admin(user):
                prop.status = PropertyStatus.EN_VERIFICATION.value
                prop.legal_status = LegalStatus.EN_COURS.value
                prop.verified_at = None
            await db.flush()
            await db.refresh(prop)
            return await _detail(db, prop, user)

    @staticmethod
    async def delete_property(*, pk: int, user) -> None:
        async with async_db_session.begin() as db:
            prop = await _get_managed(db, pk, user)
            photo_keys = list(prop.photos or [])
            doc_keys = [d.storage_key for d in prop.documents]
            await db.delete(prop)
        for key in photo_keys:
            await storage_service.delete_photo(key)
        for key in doc_keys:
            await storage_service.delete_document(key)

    @staticmethod
    async def toggle_favorite(*, pk: int, user) -> dict:
        async with async_db_session.begin() as db:
            prop = await property_dao.get(db, pk)
            if prop is None or prop.status != PropertyStatus.PUBLIE.value:
                raise errors.NotFoundError(msg='Bien introuvable.')
            existing = await favorite_dao.get(db, user.id, pk)
            if existing:
                await db.delete(existing)
                return {'is_favorite': False}
            db.add(PropertyFavorite(user_id=user.id, property_id=pk))
            return {'is_favorite': True}

    # --- Photos et justificatifs --------------------------------------------
    @staticmethod
    async def add_photo(*, pk: int, user, file) -> schema.GetPropertyDetail:
        content, ext = await storage_service.read_upload(file, storage_service.PHOTO_TYPES, 'un JPG, un PNG ou un WEBP')
        async with async_db_session.begin() as db:
            prop = await _get_managed(db, pk, user)
            if len(prop.photos or []) >= MAX_PHOTOS:
                raise errors.ForbiddenError(msg=f'{MAX_PHOTOS} photos maximum par bien.')
            key = await storage_service.store_photo(pk, content, ext)
            prop.photos = [*(prop.photos or []), key]  # nouvelle liste : SQLAlchemy voit le changement
            await db.flush()
            await db.refresh(prop)
            return await _detail(db, prop, user)

    @staticmethod
    async def remove_photo(*, pk: int, user, index: int) -> schema.GetPropertyDetail:
        async with async_db_session.begin() as db:
            prop = await _get_managed(db, pk, user)
            photos = list(prop.photos or [])
            if not 0 <= index < len(photos):
                raise errors.NotFoundError(msg='Photo introuvable.')
            key = photos.pop(index)
            prop.photos = photos
            await db.flush()
            await db.refresh(prop)
            detail = await _detail(db, prop, user)
        await storage_service.delete_photo(key)
        return detail

    @staticmethod
    async def add_document(*, pk: int, user, doc_type: str, file) -> schema.GetDocumentDetail:
        content, ext = await storage_service.read_upload(file, storage_service.DOCUMENT_TYPES, 'un PDF, un JPG ou un PNG')
        async with async_db_session.begin() as db:
            prop = await _get_managed(db, pk, user)
            if len(prop.documents or []) >= MAX_DOCUMENTS:
                raise errors.ForbiddenError(msg=f'{MAX_DOCUMENTS} justificatifs maximum par bien.')
            key = await storage_service.store_document(pk, content, ext)
            # Le nom d'origine n'est qu'un libellé : il ne sert jamais de chemin.
            name = (file.filename or 'document').replace('\\', '/').split('/')[-1][:255]
            doc = PropertyDocument(
                property_id=pk, uploaded_by_id=user.id, doc_type=doc_type, file_name=name,
                storage_key=key, content_type=storage_service.content_type_for(ext), size_bytes=len(content),
            )
            db.add(doc)
            await db.flush()
            await db.refresh(doc)
            return schema.GetDocumentDetail.model_validate(doc)

    @staticmethod
    async def list_documents(*, pk: int, user) -> list[schema.GetDocumentDetail]:
        async with async_db_session() as db:
            prop = await _get_managed(db, pk, user)
            return [schema.GetDocumentDetail.model_validate(d) for d in prop.documents]

    @staticmethod
    async def download_document(*, pk: int, doc_id: int, user) -> tuple[bytes, str, str]:
        async with async_db_session() as db:
            await _get_managed(db, pk, user)
            doc = await document_dao.get(db, doc_id)
            if doc is None or doc.property_id != pk:
                raise errors.NotFoundError(msg='Document introuvable.')
            key, content_type, name = doc.storage_key, doc.content_type, doc.file_name
        return await storage_service.load_document(key), content_type, name

    # --- Signalements --------------------------------------------------------
    @staticmethod
    async def report_property(*, pk: int, user, obj: schema.CreateReportParam) -> dict:
        async with async_db_session.begin() as db:
            prop = await property_dao.get(db, pk)
            if prop is None or prop.status != PropertyStatus.PUBLIE.value:
                raise errors.NotFoundError(msg='Bien introuvable.')
            if await report_dao.get_open(db, pk, user.id):
                raise errors.ForbiddenError(msg='Vous avez déjà signalé cette annonce : notre équipe la traite.')
            db.add(PropertyReport(property_id=pk, reporter_id=user.id, reason=str(obj.reason), details=obj.details))
        return {'received': True}

    # --- Visites -------------------------------------------------------------
    @staticmethod
    def _visit_detail(visit: Visit, with_buyer: bool) -> schema.GetVisitDetail:
        return schema.GetVisitDetail(
            id=visit.id, property_id=visit.property_id, property_title=visit.property.title,
            property_place=_place(visit.property), kind=visit.kind, scheduled_at=visit.scheduled_at,
            note=visit.note, status=visit.status,
            buyer_name=display_name(visit.buyer) if with_buyer else None,
            buyer_phone=getattr(visit.buyer, 'phone', None) if with_buyer else None,
        )

    @staticmethod
    async def create_visit(*, user, obj: schema.CreateVisitParam) -> schema.GetVisitDetail:
        scheduled = obj.scheduled_at if obj.scheduled_at.tzinfo else obj.scheduled_at.replace(tzinfo=timezone.tz_info)
        if scheduled < timezone.now():
            raise errors.ForbiddenError(msg='Choisissez une date à venir.')
        async with async_db_session.begin() as db:
            prop = await property_dao.get(db, obj.property_id)
            if prop is None or prop.status != PropertyStatus.PUBLIE.value:
                raise errors.NotFoundError(msg='Bien introuvable.')
            if await visit_dao.has_open(db, prop.id, user.id):
                raise errors.ForbiddenError(msg='Vous avez déjà une demande de visite en cours pour ce bien.')
            visit = Visit(property_id=prop.id, buyer_id=user.id, kind=str(obj.kind), scheduled_at=scheduled, note=obj.note)
            db.add(visit)
            await db.flush()
            visit = await visit_dao.get(db, visit.id)
            return EstoraService._visit_detail(visit, with_buyer=False)

    @staticmethod
    async def list_visits(*, user, received: bool) -> list[schema.GetVisitDetail]:
        async with async_db_session() as db:
            stmt = visit_dao.for_owner(user.id) if received else visit_dao.for_buyer(user.id)
            visits = (await db.execute(stmt.limit(200))).scalars().all()
            return [EstoraService._visit_detail(v, with_buyer=received) for v in visits]

    @staticmethod
    async def update_visit_status(*, pk: int, user, obj: schema.UpdateVisitStatusParam) -> schema.GetVisitDetail:
        async with async_db_session.begin() as db:
            visit = await visit_dao.get(db, pk)
            if visit is None:
                raise errors.NotFoundError(msg='Visite introuvable.')
            manages = _can_manage(user, visit.property.owner_id)
            is_buyer = visit.buyer_id == user.id
            if not (manages or is_buyer):
                raise errors.ForbiddenError(msg="Cette visite ne vous concerne pas.")
            # L'acheteur peut seulement annuler ; le collaborateur confirme et clôture.
            if not manages and str(obj.status) != 'annulee':
                raise errors.ForbiddenError(msg='Vous pouvez seulement annuler votre visite.')
            if visit.status in ('effectuee', 'annulee'):
                raise errors.ForbiddenError(msg='Cette visite est déjà clôturée.')
            if str(obj.status) == 'demandee':
                raise errors.ForbiddenError(msg='Une visite ne peut pas revenir à « demandée ».')
            visit.status = str(obj.status)
            await db.flush()
            return EstoraService._visit_detail(visit, with_buyer=manages)

    # --- Espace collaborateur ------------------------------------------------
    @staticmethod
    async def become_collaborator(*, user, obj: schema.UpdateProfileParam) -> dict:
        """Ouvre l'espace pro : rôle collaborateur + fiche (la certification reste à l'admin)."""
        async with async_db_session.begin() as db:
            db_user = await user_dao.get_with_relation(db, id=user.id, populates=['roles'])
            if not is_collaborator(db_user):
                role = await role_dao.get_by_name(db, RoleEnum.COLLABORATEUR.value)
                if role is None:
                    role = Role(name=RoleEnum.COLLABORATEUR.value)
                    db.add(role)
                    await db.flush()
                db_user.roles.append(role)
            profile = await profile_dao.get_or_create(db, user.id)
            for field, value in obj.model_dump(exclude_unset=True).items():
                setattr(profile, field, value)
            await db.flush()
            x_id = db_user.x_id
        await redis_client.delete(f'{settings.JWT_USER_REDIS_PREFIX}:{x_id}')
        return {'roles': sorted(role_names(db_user) | {RoleEnum.COLLABORATEUR.value})}

    @staticmethod
    async def dashboard(*, user) -> schema.DashboardDetail:
        async with async_db_session() as db:
            counts = await property_dao.count_by_status(db, user.id)
            totals = await dossier_dao.commission_totals(db, user.id)
            profile = await profile_dao.get(db, user.id)
            stages = await dossier_dao.count_by_stage(db, user.id)
            closed = stages.get('vendu', 0) + stages.get('abandonne', 0)
            return schema.DashboardDetail(
                name=display_name(user), is_certified=bool(profile and profile.is_certified),
                properties_published=counts.get('publie', 0),
                properties_pending=counts.get('en_verification', 0),
                properties_rejected=counts.get('rejete', 0),
                properties_sold=counts.get('vendu', 0),
                open_visits=await visit_dao.count_open_for_owner(db, user.id),
                dossiers_open=sum(stages.values()) - closed,
                dossiers_total=sum(stages.values()),
                commission_estimated=totals.get('estimee', 0),
                commission_validated=totals.get('validee', 0),
                commission_paid=totals.get('payee', 0),
            )

    @staticmethod
    def _dossier_detail(d: Dossier) -> schema.GetDossierDetail:
        return schema.GetDossierDetail(
            id=d.id, property_id=d.property_id, property_title=d.property.title,
            client_name=d.client_name, client_phone=d.client_phone, stage=d.stage,
            commission_amount=d.commission_amount, commission_status=d.commission_status,
            note=d.note, created_time=d.created_time,
        )

    @staticmethod
    async def list_dossiers(*, user) -> list[schema.GetDossierDetail]:
        async with async_db_session() as db:
            rows = (await db.execute(dossier_dao.for_collaborator(user.id).limit(200))).scalars().all()
            return [EstoraService._dossier_detail(d) for d in rows]

    @staticmethod
    async def create_dossier(*, user, obj: schema.CreateDossierParam) -> schema.GetDossierDetail:
        async with async_db_session.begin() as db:
            prop = await _get_managed(db, obj.property_id, user)
            if prop.status != PropertyStatus.PUBLIE.value:
                raise errors.ForbiddenError(msg="Un dossier s'ouvre sur une annonce publiée.")
            dossier = Dossier(
                property_id=prop.id, collaborator_id=user.id, client_name=obj.client_name.strip(),
                client_phone=obj.client_phone, note=obj.note,
                # Estimation calculée côté serveur, jamais saisie par le collaborateur.
                commission_amount=round(prop.price * settings.ESTORA_COMMISSION_RATE),
            )
            db.add(dossier)
            await db.flush()
            dossier = await dossier_dao.get(db, dossier.id)
            return EstoraService._dossier_detail(dossier)

    @staticmethod
    async def update_dossier_stage(*, pk: int, user, obj: schema.UpdateDossierStageParam) -> schema.GetDossierDetail:
        async with async_db_session.begin() as db:
            dossier = await dossier_dao.get(db, pk)
            if dossier is None:
                raise errors.NotFoundError(msg='Dossier introuvable.')
            if not _can_manage(user, dossier.collaborator_id):
                raise errors.ForbiddenError(msg="Ce dossier ne vous appartient pas.")
            if dossier.stage == DossierStage.VENDU.value and not is_admin(user):
                raise errors.ForbiddenError(msg='Un dossier vendu ne peut plus être modifié.')
            # La vente actée retire le bien du catalogue ; un bien ne se vend qu'une fois.
            if obj.stage == DossierStage.VENDU:
                if dossier.property.status != PropertyStatus.PUBLIE.value:
                    raise errors.ForbiddenError(msg="Ce bien n'est plus en vente : la vente ne peut pas être actée.")
                dossier.property.status = PropertyStatus.VENDU.value
            dossier.stage = str(obj.stage)
            await db.flush()
            return EstoraService._dossier_detail(dossier)

    @staticmethod
    def list_plans() -> list[schema.PlanDetail]:
        return list(PLANS.values())

    @staticmethod
    async def request_subscription(*, user, obj: schema.CreateSubscriptionParam) -> schema.GetSubscriptionDetail:
        async with async_db_session.begin() as db:
            for sub in await subscription_dao.for_user(db, user.id):
                if sub.status == SubscriptionStatus.EN_ATTENTE.value:
                    raise errors.ForbiddenError(msg="Une demande d'abonnement est déjà en cours de traitement.")
            sub = Subscription(
                user_id=user.id, plan=str(obj.plan), amount=PLANS[str(obj.plan)].price_monthly,
                payment_reference=obj.payment_reference,
            )
            db.add(sub)
            await db.flush()
            sub = await subscription_dao.get(db, sub.id)
            return _subscription_detail(sub)

    @staticmethod
    async def my_subscriptions(*, user) -> list[schema.GetSubscriptionDetail]:
        async with async_db_session() as db:
            return [_subscription_detail(s) for s in await subscription_dao.for_user(db, user.id)]

    # --- Administration ------------------------------------------------------
    @staticmethod
    async def admin_pending(*, admin) -> list[schema.GetPropertyDetail]:
        async with async_db_session() as db:
            stmt = property_dao.search(status=PropertyStatus.EN_VERIFICATION.value).limit(200)
            props = list((await db.execute(stmt)).scalars().all())
            details = await _property_details(db, props, admin.id)
            for detail, prop in zip(details, props):
                detail.verification_note = prop.verification_note
            return details

    @staticmethod
    async def admin_decide(*, pk: int, admin, obj: schema.VerificationParam) -> schema.GetPropertyDetail:
        if obj.status not in (PropertyStatus.PUBLIE, PropertyStatus.REJETE, PropertyStatus.EN_VERIFICATION):
            raise errors.ForbiddenError(msg='Décision attendue : publier, rejeter ou remettre en vérification.')
        if obj.status == PropertyStatus.REJETE and not (obj.note or '').strip():
            raise errors.ForbiddenError(msg='Un rejet doit être motivé par écrit.')
        async with async_db_session.begin() as db:
            prop = await property_dao.get(db, pk)
            if prop is None:
                raise errors.NotFoundError(msg='Bien introuvable.')
            prop.status = str(obj.status)
            prop.legal_status = str(obj.legal_status)
            prop.verification_note = obj.note
            prop.verified_by_id = admin.id
            prop.verified_at = timezone.now() if obj.legal_status == LegalStatus.VERIFIE else None
            await db.flush()
            await db.refresh(prop)
            return await _detail(db, prop, admin)

    @staticmethod
    async def admin_reports(*, status: str | None) -> list[schema.GetReportDetail]:
        async with async_db_session() as db:
            rows = (await db.execute(report_dao.get_list(status).limit(200))).scalars().all()
            return [EstoraService._report_detail(r) for r in rows]

    @staticmethod
    def _report_detail(r: PropertyReport) -> schema.GetReportDetail:
        return schema.GetReportDetail(
            id=r.id, property_id=r.property_id, property_title=r.property.title, reason=r.reason,
            details=r.details, status=r.status, resolution_note=r.resolution_note,
            reporter_name=display_name(r.reporter), created_time=r.created_time,
        )

    @staticmethod
    async def admin_resolve_report(*, pk: int, obj: schema.ResolveReportParam) -> schema.GetReportDetail:
        if obj.status == ReportStatus.OUVERT:
            raise errors.ForbiddenError(msg='Décision attendue : traité ou rejeté.')
        async with async_db_session.begin() as db:
            report = await report_dao.get(db, pk)
            if report is None:
                raise errors.NotFoundError(msg='Signalement introuvable.')
            report.status = str(obj.status)
            report.resolution_note = obj.resolution_note
            report.resolved_at = timezone.now()
            if obj.unpublish and report.property.status == PropertyStatus.PUBLIE.value:
                report.property.status = PropertyStatus.REJETE.value
                report.property.verification_note = (
                    obj.resolution_note or "Annonce retirée à la suite d'un signalement.")
            await db.flush()
            return EstoraService._report_detail(report)

    @staticmethod
    async def admin_subscriptions(*, status: str | None) -> list[schema.GetSubscriptionDetail]:
        async with async_db_session() as db:
            rows = (await db.execute(subscription_dao.get_list(status).limit(200))).scalars().all()
            return [_subscription_detail(s) for s in rows]

    @staticmethod
    async def admin_activate_subscription(*, pk: int, obj: schema.SubscriptionDecisionParam) -> schema.GetSubscriptionDetail:
        async with async_db_session.begin() as db:
            sub = await subscription_dao.get(db, pk)
            if sub is None:
                raise errors.NotFoundError(msg='Abonnement introuvable.')
            if sub.status != SubscriptionStatus.EN_ATTENTE.value:
                raise errors.ForbiddenError(msg='Seule une demande en attente peut être activée.')
            now = timezone.now()
            sub.status = SubscriptionStatus.ACTIVE.value
            sub.activated_at = now
            sub.expires_at = now + timedelta(days=30 * obj.months)
            sub.admin_note = obj.admin_note
            await db.flush()
            return _subscription_detail(sub)

    @staticmethod
    async def admin_cancel_subscription(*, pk: int, obj: schema.SubscriptionDecisionParam) -> schema.GetSubscriptionDetail:
        async with async_db_session.begin() as db:
            sub = await subscription_dao.get(db, pk)
            if sub is None:
                raise errors.NotFoundError(msg='Abonnement introuvable.')
            sub.status = SubscriptionStatus.ANNULEE.value
            sub.admin_note = obj.admin_note
            await db.flush()
            return _subscription_detail(sub)

    @staticmethod
    async def admin_update_commission(*, pk: int, obj: schema.UpdateCommissionParam) -> schema.GetDossierDetail:
        async with async_db_session.begin() as db:
            dossier = await dossier_dao.get(db, pk)
            if dossier is None:
                raise errors.NotFoundError(msg='Dossier introuvable.')
            # Une commission n'est due que sur une vente actée.
            if obj.commission_status != CommissionStatus.ESTIMEE and dossier.stage != DossierStage.VENDU.value:
                raise errors.ForbiddenError(msg="La commission ne peut être validée que sur un dossier vendu.")
            dossier.commission_status = str(obj.commission_status)
            if obj.commission_amount is not None:
                dossier.commission_amount = obj.commission_amount
            await db.flush()
            return EstoraService._dossier_detail(dossier)

    @staticmethod
    async def _member_detail(db, user) -> schema.GetMemberDetail:
        profile = await profile_dao.get(db, user.id)
        return schema.GetMemberDetail(
            id=user.id, name=display_name(user), phone=user.phone, roles=sorted(role_names(user)),
            is_certified=bool(profile and profile.is_certified), status=user.status, join_time=user.join_time,
        )

    @staticmethod
    async def admin_members(*, q: str | None) -> list[schema.GetMemberDetail]:
        async with async_db_session() as db:
            users = (await db.execute(user_dao.get_customer_list(q=q).limit(200))).scalars().all()
            profiles = await profile_dao.get_map(db, [u.id for u in users])
            return [
                schema.GetMemberDetail(
                    id=u.id, name=display_name(u), phone=u.phone, roles=sorted(role_names(u)),
                    is_certified=bool(profiles.get(u.id) and profiles[u.id].is_certified),
                    status=u.status, join_time=u.join_time,
                )
                for u in users
            ]

    @staticmethod
    async def admin_set_role(*, pk: int, admin, obj: schema.SetRoleParam) -> schema.GetMemberDetail:
        if pk == admin.id and obj.role != RoleEnum.ADMIN.value:
            raise errors.ForbiddenError(msg='Vous ne pouvez pas retirer votre propre accès admin.')
        async with async_db_session.begin() as db:
            user = await user_dao.get_with_relation(db, id=pk, populates=['roles'])
            if user is None:
                raise errors.NotFoundError(msg='Membre introuvable.')
            role = await role_dao.get_by_name(db, obj.role)
            if role is None:
                role = Role(name=obj.role)
                db.add(role)
                await db.flush()
            user.roles[:] = [role]
            if obj.role in (RoleEnum.COLLABORATEUR.value, RoleEnum.AGENT_TERRAIN.value):
                await profile_dao.get_or_create(db, user.id)
            await db.flush()
            detail = await EstoraService._member_detail(db, user)
            x_id = user.x_id
        # Le middleware JWT met les rôles en cache : on l'invalide tout de suite.
        await redis_client.delete(f'{settings.JWT_USER_REDIS_PREFIX}:{x_id}')
        return detail

    @staticmethod
    async def admin_set_certification(*, pk: int, obj: schema.SetCertificationParam) -> schema.GetMemberDetail:
        async with async_db_session.begin() as db:
            user = await user_dao.get_with_relation(db, id=pk, populates=['roles'])
            if user is None or not is_collaborator(user):
                raise errors.NotFoundError(msg='Collaborateur introuvable.')
            profile = await profile_dao.get_or_create(db, user.id)
            profile.is_certified = obj.is_certified
            profile.certified_at = timezone.now() if obj.is_certified else None
            await db.flush()
            return await EstoraService._member_detail(db, user)


estora_service: EstoraService = EstoraService()
