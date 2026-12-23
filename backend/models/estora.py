"""Modèles du domaine EstoraCI : biens, justificatifs, visites, dossiers,
signalements et abonnements. Tous les montants sont des entiers en FCFA."""
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.common.model import Base, id_key


class CollaboratorProfile(Base):
    """Fiche publique d'un collaborateur (apporteur d'affaires, agent terrain)."""

    __tablename__ = 'collaborator_profile'

    id: Mapped[id_key] = mapped_column(init=False)
    user_id: Mapped[int] = mapped_column(sa.ForeignKey('user.id', ondelete='CASCADE'), unique=True, index=True)
    agency_name: Mapped[str | None] = mapped_column(sa.String(160), default=None)
    zone: Mapped[str | None] = mapped_column(sa.String(160), default=None)
    bio: Mapped[str | None] = mapped_column(sa.Text, default=None)
    # Numéro affiché aux acheteurs pour la visite vidéo (sinon : numéro du compte).
    whatsapp: Mapped[str | None] = mapped_column(sa.String(20), default=None)
    # Posé uniquement par l'administration.
    is_certified: Mapped[bool] = mapped_column(sa.Boolean, default=False, server_default='0')
    certified_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), default=None)


class Property(Base):
    """Un terrain ou une maison mis en vente."""

    __tablename__ = 'property'

    id: Mapped[id_key] = mapped_column(init=False)
    owner_id: Mapped[int] = mapped_column(sa.ForeignKey('user.id', ondelete='CASCADE'), index=True)
    title: Mapped[str] = mapped_column(sa.String(160))
    kind: Mapped[str] = mapped_column(sa.String(20), index=True)          # terrain | maison
    price: Mapped[int] = mapped_column(sa.BigInteger, index=True)
    surface_m2: Mapped[int] = mapped_column(sa.Integer)
    commune: Mapped[str] = mapped_column(sa.String(80), index=True)
    quartier: Mapped[str | None] = mapped_column(sa.String(120), default=None)
    description: Mapped[str | None] = mapped_column(sa.Text, default=None)
    bedrooms: Mapped[int | None] = mapped_column(sa.Integer, default=None)
    bathrooms: Mapped[int | None] = mapped_column(sa.Integer, default=None)
    features: Mapped[list] = mapped_column(sa.JSON, default_factory=list)
    # Clés des photos dans le stockage (servies par /api/v1/media/...).
    photos: Mapped[list] = mapped_column(sa.JSON, default_factory=list)
    latitude: Mapped[float | None] = mapped_column(sa.Float, default=None)
    longitude: Mapped[float | None] = mapped_column(sa.Float, default=None)
    document_type: Mapped[str] = mapped_column(sa.String(40), default='autre', server_default='autre', index=True)
    # Seule l'administration peut passer un titre à « verifie ».
    legal_status: Mapped[str] = mapped_column(sa.String(20), default='en_cours', server_default='en_cours')
    status: Mapped[str] = mapped_column(
        sa.String(20), default='en_verification', server_default='en_verification', index=True
    )
    # Motif écrit de la dernière décision (publication, rejet, retrait).
    verification_note: Mapped[str | None] = mapped_column(sa.Text, default=None)
    verified_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey('user.id', ondelete='SET NULL'), default=None)
    verified_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), default=None)

    owner: Mapped['User'] = relationship(init=False, lazy='selectin', foreign_keys=[owner_id])  # noqa: F821
    documents: Mapped[list['PropertyDocument']] = relationship(
        init=False, lazy='selectin', cascade='all, delete-orphan', back_populates='property'
    )


class PropertyDocument(Base):
    """Justificatif foncier (ACD, titre foncier...). Jamais public."""

    __tablename__ = 'property_document'

    id: Mapped[id_key] = mapped_column(init=False)
    property_id: Mapped[int] = mapped_column(sa.ForeignKey('property.id', ondelete='CASCADE'), index=True)
    uploaded_by_id: Mapped[int | None] = mapped_column(sa.ForeignKey('user.id', ondelete='SET NULL'))
    doc_type: Mapped[str] = mapped_column(sa.String(40))
    file_name: Mapped[str] = mapped_column(sa.String(255))
    # Clé de l'objet dans le bucket PRIVÉ : jamais renvoyée au client.
    storage_key: Mapped[str] = mapped_column(sa.String(255))
    content_type: Mapped[str] = mapped_column(sa.String(80))
    size_bytes: Mapped[int] = mapped_column(sa.Integer)

    property: Mapped[Property] = relationship(init=False, back_populates='documents', lazy='noload')


class PropertyFavorite(Base):
    __tablename__ = 'property_favorite'
    __table_args__ = (sa.UniqueConstraint('user_id', 'property_id', name='uq_favorite_user_property'),)

    id: Mapped[id_key] = mapped_column(init=False)
    user_id: Mapped[int] = mapped_column(sa.ForeignKey('user.id', ondelete='CASCADE'), index=True)
    property_id: Mapped[int] = mapped_column(sa.ForeignKey('property.id', ondelete='CASCADE'), index=True)


class Visit(Base):
    """Demande de visite : sur place ou en vidéo WhatsApp (diaspora)."""

    __tablename__ = 'visit'

    id: Mapped[id_key] = mapped_column(init=False)
    property_id: Mapped[int] = mapped_column(sa.ForeignKey('property.id', ondelete='CASCADE'), index=True)
    buyer_id: Mapped[int] = mapped_column(sa.ForeignKey('user.id', ondelete='CASCADE'), index=True)
    kind: Mapped[str] = mapped_column(sa.String(20))                       # physique | video_whatsapp
    scheduled_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(sa.Text, default=None)
    status: Mapped[str] = mapped_column(sa.String(20), default='demandee', server_default='demandee', index=True)

    property: Mapped[Property] = relationship(init=False, lazy='selectin')
    buyer: Mapped['User'] = relationship(init=False, lazy='selectin', foreign_keys=[buyer_id])  # noqa: F821


class Dossier(Base):
    """Suivi d'un client par un collaborateur, du premier contact à la vente."""

    __tablename__ = 'dossier'

    id: Mapped[id_key] = mapped_column(init=False)
    property_id: Mapped[int] = mapped_column(sa.ForeignKey('property.id', ondelete='CASCADE'), index=True)
    collaborator_id: Mapped[int] = mapped_column(sa.ForeignKey('user.id', ondelete='CASCADE'), index=True)
    client_name: Mapped[str] = mapped_column(sa.String(120))
    client_phone: Mapped[str | None] = mapped_column(sa.String(20), default=None)
    stage: Mapped[str] = mapped_column(sa.String(30), default='contact', server_default='contact', index=True)
    commission_amount: Mapped[int] = mapped_column(sa.BigInteger, default=0, server_default='0')
    commission_status: Mapped[str] = mapped_column(sa.String(20), default='estimee', server_default='estimee')
    note: Mapped[str | None] = mapped_column(sa.Text, default=None)

    property: Mapped[Property] = relationship(init=False, lazy='selectin')


class PropertyReport(Base):
    """Signalement d'une annonce (indisponible, fausse, inexistante...)."""

    __tablename__ = 'property_report'

    id: Mapped[id_key] = mapped_column(init=False)
    property_id: Mapped[int] = mapped_column(sa.ForeignKey('property.id', ondelete='CASCADE'), index=True)
    reporter_id: Mapped[int] = mapped_column(sa.ForeignKey('user.id', ondelete='CASCADE'), index=True)
    reason: Mapped[str] = mapped_column(sa.String(40))
    details: Mapped[str | None] = mapped_column(sa.Text, default=None)
    status: Mapped[str] = mapped_column(sa.String(20), default='ouvert', server_default='ouvert', index=True)
    resolution_note: Mapped[str | None] = mapped_column(sa.Text, default=None)
    resolved_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), default=None)

    property: Mapped[Property] = relationship(init=False, lazy='selectin')
    reporter: Mapped['User'] = relationship(init=False, lazy='selectin', foreign_keys=[reporter_id])  # noqa: F821


class Subscription(Base):
    """Abonnement d'une entreprise qui publie des biens (modèle économique).

    `created_time` date la demande : au-delà de 48 h sans activation, elle est
    remontée comme « en retard » à l'administration.
    """

    __tablename__ = 'subscription'

    id: Mapped[id_key] = mapped_column(init=False)
    user_id: Mapped[int] = mapped_column(sa.ForeignKey('user.id', ondelete='CASCADE'), index=True)
    plan: Mapped[str] = mapped_column(sa.String(20))
    amount: Mapped[int] = mapped_column(sa.BigInteger)
    payment_reference: Mapped[str | None] = mapped_column(sa.String(120), default=None)
    status: Mapped[str] = mapped_column(sa.String(20), default='en_attente', server_default='en_attente', index=True)
    activated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), default=None)
    expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), default=None)
    admin_note: Mapped[str | None] = mapped_column(sa.Text, default=None)

    user: Mapped['User'] = relationship(init=False, lazy='selectin', foreign_keys=[user_id])  # noqa: F821
