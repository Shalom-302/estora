"""
Modèles SQLAlchemy du domaine « EstoraCI ».

Couvre les modules du MVP : biens (terrains / maisons), justificatifs fonciers,
favoris, visites, dossiers clients et commissions des collaborateurs.

Conventions (identiques au domaine Faith) :
- SQLAlchemy 2.0 : annotations `Mapped[...]` + `mapped_column(...)`.
- On RÉUTILISE le modèle `User` du plugin `advanced_auth` (UUID + rôles) :
  toutes les clés étrangères « utilisateur » pointent vers la table `user`.
- Toutes les tables sont préfixées `estora_` pour ne jamais entrer en
  collision avec les tables des plugins du boilerplate Kaapi.
- Les montants sont des ENTIERS en FCFA (le franc CFA n'a pas de centimes).
"""
import datetime
import uuid
from typing import List, Optional

from sqlalchemy import (
    BigInteger, Boolean, DateTime, ForeignKey, Integer, JSON, String, Text,
    UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
# Import explicite pour que les relations `Mapped["User"]` se résolvent.
from app.plugins.advanced_auth.models import User


# ---------------------------------------------------------------------------
# Valeurs autorisées (chaînes simples : lisibles en base et côté mobile)
# ---------------------------------------------------------------------------
PROPERTY_KINDS = ("terrain", "maison")
DOCUMENT_TYPES = (
    "acd",                     # Arrêté de Concession Définitive
    "titre_foncier",
    "attestation_villageoise",
    "lettre_attribution",
    "autre",
)
LEGAL_STATUSES = ("verifie", "en_cours", "non_verifie")
PROPERTY_STATUSES = ("brouillon", "en_verification", "publie", "rejete", "vendu")
VISIT_MODES = ("physique", "video_whatsapp")
VISIT_STATUSES = ("demandee", "confirmee", "effectuee", "annulee")
DOSSIER_STAGES = (
    "contact", "visite_planifiee", "visite_effectuee", "offre", "notaire",
    "vendu", "abandonne",
)
COMMISSION_STATUSES = ("estimee", "validee", "payee")
REPORT_REASONS = (
    "indisponible", "informations_fausses", "bien_inexistant", "arnaque", "autre",
)
REPORT_STATUSES = ("ouvert", "traite", "rejete")
SUBSCRIPTION_PLANS = ("starter", "pro", "agence")
SUBSCRIPTION_STATUSES = ("en_attente", "active", "expiree", "annulee")


# ---------------------------------------------------------------------------
# Module COLLABORATEURS
# ---------------------------------------------------------------------------
class CollaboratorProfile(Base):
    """Fiche métier d'un collaborateur (apporteur d'affaires / agent terrain)."""
    __tablename__ = "estora_collaborator_profiles"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id"), nullable=False, unique=True, index=True
    )
    # Certifié = identité et engagement vérifiés par l'équipe EstoraCI.
    is_certified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    whatsapp_phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    zone: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    user: Mapped["User"] = relationship("User", lazy="selectin")


# ---------------------------------------------------------------------------
# Module BIENS
# ---------------------------------------------------------------------------
class Property(Base):
    """Un terrain ou une maison proposé à la vente par un collaborateur."""
    __tablename__ = "estora_properties"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    kind: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    transaction: Mapped[str] = mapped_column(String(20), nullable=False, default="vente")
    price: Mapped[int] = mapped_column(BigInteger, nullable=False)       # FCFA
    area_m2: Mapped[int] = mapped_column(Integer, nullable=False)
    commune: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    quartier: Mapped[str] = mapped_column(String(120), nullable=False)
    bedrooms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    photos: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    features: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    # --- Statut juridique (cœur de la promesse EstoraCI) ---
    document_type: Mapped[str] = mapped_column(String(40), nullable=False, default="autre")
    legal_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="non_verifie", index=True
    )
    verified_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    verified_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id"), nullable=True
    )
    verification_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # --- Cycle de vie de l'annonce ---
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="en_verification", index=True
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # `lazy="selectin"` : stratégie compatible avec les sessions ASYNC.
    owner: Mapped["User"] = relationship(
        "User", foreign_keys=[owner_id], lazy="selectin"
    )
    documents: Mapped[List["PropertyDocument"]] = relationship(
        back_populates="property", cascade="all, delete-orphan", lazy="selectin"
    )
    favorites: Mapped[List["PropertyFavorite"]] = relationship(
        back_populates="property", cascade="all, delete-orphan", lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<Property(id={self.id}, title='{self.title[:30]}')>"


class PropertyDocument(Base):
    """Un justificatif (ACD, titre foncier, plan de bornage...) joint à un bien.

    Donnée SENSIBLE : jamais exposée aux acheteurs. Seuls le collaborateur
    propriétaire de l'annonce et les administrateurs peuvent la lire.
    """
    __tablename__ = "estora_property_documents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("estora_properties.id"), nullable=False, index=True
    )
    uploaded_by_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id"), nullable=False
    )
    doc_type: Mapped[str] = mapped_column(String(40), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Chemin relatif sous `uploads/` (jamais servi en statique).
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    content_type: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    property: Mapped["Property"] = relationship(back_populates="documents")


class PropertyFavorite(Base):
    """Un bien mis en favori par un utilisateur."""
    __tablename__ = "estora_property_favorites"
    __table_args__ = (
        UniqueConstraint("user_id", "property_id", name="uq_estora_property_favorite"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id"), nullable=False, index=True
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("estora_properties.id"), nullable=False, index=True
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    property: Mapped["Property"] = relationship(back_populates="favorites")


# ---------------------------------------------------------------------------
# Module VISITES
# ---------------------------------------------------------------------------
class Visit(Base):
    """Demande de visite (sur place ou en vidéo WhatsApp) d'un acheteur."""
    __tablename__ = "estora_visits"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("estora_properties.id"), nullable=False, index=True
    )
    requester_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id"), nullable=False, index=True
    )
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="physique")
    scheduled_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="demandee")
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    property: Mapped["Property"] = relationship("Property", lazy="selectin")
    requester: Mapped["User"] = relationship("User", lazy="selectin")


# ---------------------------------------------------------------------------
# Module DOSSIERS CLIENTS & COMMISSIONS
# ---------------------------------------------------------------------------
class Dossier(Base):
    """Dossier client suivi par un collaborateur, de la prise de contact à la vente.

    La commission est portée par le dossier : estimée à la création, validée
    par un administrateur une fois la vente actée, puis marquée payée.
    """
    __tablename__ = "estora_dossiers"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True
    )
    collaborator_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id"), nullable=False, index=True
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("estora_properties.id"), nullable=False, index=True
    )
    # Le client n'a pas forcément de compte (prospect amené par le collaborateur).
    client_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id"), nullable=True
    )
    client_name: Mapped[str] = mapped_column(String(160), nullable=False)
    client_phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    stage: Mapped[str] = mapped_column(String(30), nullable=False, default="contact")
    commission_amount: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    commission_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="estimee"
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    property: Mapped["Property"] = relationship("Property", lazy="selectin")


# ---------------------------------------------------------------------------
# Module SIGNALEMENTS
# ---------------------------------------------------------------------------
class PropertyReport(Base):
    """Signalement d'une annonce par un utilisateur (indisponible, mensongère...).

    Réponse directe aux avis laissés sur les plateformes d'annonces : un
    acheteur doit pouvoir signaler un bien, et la plateforme doit trancher.
    """
    __tablename__ = "estora_property_reports"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("estora_properties.id"), nullable=False, index=True
    )
    reporter_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id"), nullable=False, index=True
    )
    reason: Mapped[str] = mapped_column(String(40), nullable=False)
    details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ouvert", index=True)
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    resolved_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)

    property: Mapped["Property"] = relationship("Property", lazy="selectin")
    reporter: Mapped["User"] = relationship("User", lazy="selectin")


# ---------------------------------------------------------------------------
# Module ABONNEMENTS (modèle économique : les entreprises qui publient paient)
# ---------------------------------------------------------------------------
class Subscription(Base):
    """Abonnement d'une entreprise / d'un collaborateur qui publie des biens.

    `requested_at` est horodaté à la demande : une demande payée et toujours
    `en_attente` après 48 h est remontée comme « en retard » à l'administration.
    """
    __tablename__ = "estora_subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id"), nullable=False, index=True
    )
    plan: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="en_attente", index=True)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)  # FCFA
    payment_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    requested_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    activated_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    admin_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    user: Mapped["User"] = relationship("User", lazy="selectin")


# Liste des tables Estora — utilisée pour la création ciblée du schéma
# (voir `app/estora_init.py`).
ESTORA_TABLES = [
    CollaboratorProfile.__table__,
    Property.__table__,
    PropertyDocument.__table__,
    PropertyFavorite.__table__,
    Visit.__table__,
    Dossier.__table__,
    PropertyReport.__table__,
    Subscription.__table__,
]
