"""Schémas d'entrée et de sortie du domaine EstoraCI."""
from datetime import datetime

from pydantic import ConfigDict, Field

from backend.common.enums import (
    CommissionStatus,
    DocumentType,
    DossierStage,
    LegalStatus,
    PropertyKind,
    PropertyStatus,
    ReportReason,
    ReportStatus,
    SubscriptionPlan,
    SubscriptionStatus,
    VisitKind,
    VisitStatus,
)
from backend.common.schema import SchemaBase


# --- Biens -------------------------------------------------------------------
class PropertyBase(SchemaBase):
    title: str = Field(min_length=5, max_length=160)
    kind: PropertyKind
    price: int = Field(gt=0, le=100_000_000_000, description='Prix en FCFA')
    surface_m2: int = Field(gt=0, le=10_000_000)
    commune: str = Field(min_length=2, max_length=80)
    quartier: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    bedrooms: int | None = Field(default=None, ge=0, le=100)
    bathrooms: int | None = Field(default=None, ge=0, le=100)
    features: list[str] = Field(default_factory=list, max_length=30)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    document_type: DocumentType = DocumentType.AUTRE


class CreatePropertyParam(PropertyBase):
    pass


class UpdatePropertyParam(SchemaBase):
    title: str | None = Field(default=None, min_length=5, max_length=160)
    kind: PropertyKind | None = None
    price: int | None = Field(default=None, gt=0, le=100_000_000_000)
    surface_m2: int | None = Field(default=None, gt=0, le=10_000_000)
    commune: str | None = Field(default=None, min_length=2, max_length=80)
    quartier: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    bedrooms: int | None = Field(default=None, ge=0, le=100)
    bathrooms: int | None = Field(default=None, ge=0, le=100)
    features: list[str] | None = Field(default=None, max_length=30)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    document_type: DocumentType | None = None


class CollaboratorPublic(SchemaBase):
    id: int
    name: str
    agency_name: str | None = None
    zone: str | None = None
    is_certified: bool = False
    sales_count: int = 0
    # Numéro pour la visite vidéo WhatsApp (chiffres, indicatif compris).
    whatsapp: str | None = None


class GetPropertyDetail(PropertyBase):
    id: int
    legal_status: LegalStatus
    status: PropertyStatus
    price_per_m2: int
    photos: list[str] = Field(default_factory=list, description='Chemins à préfixer par l’adresse de l’API')
    is_favorite: bool = False
    documents_count: int = 0
    # Motif de la dernière décision : visible du propriétaire et de l'administration.
    verification_note: str | None = None
    verified_at: datetime | None = None
    created_time: datetime
    collaborator: CollaboratorPublic


class GetDocumentDetail(SchemaBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    doc_type: str
    file_name: str
    content_type: str
    size_bytes: int
    created_time: datetime


class VerificationParam(SchemaBase):
    status: PropertyStatus
    legal_status: LegalStatus
    note: str | None = Field(default=None, max_length=2000)


# --- Visites -----------------------------------------------------------------
class CreateVisitParam(SchemaBase):
    property_id: int
    kind: VisitKind
    scheduled_at: datetime
    note: str | None = Field(default=None, max_length=1000)


class UpdateVisitStatusParam(SchemaBase):
    status: VisitStatus


class GetVisitDetail(SchemaBase):
    id: int
    property_id: int
    property_title: str
    property_place: str
    kind: VisitKind
    scheduled_at: datetime
    note: str | None = None
    status: VisitStatus
    buyer_name: str | None = None
    buyer_phone: str | None = None


# --- Espace collaborateur ----------------------------------------------------
class DashboardDetail(SchemaBase):
    name: str
    is_certified: bool
    properties_published: int
    properties_pending: int
    properties_rejected: int
    properties_sold: int
    open_visits: int
    dossiers_open: int
    dossiers_total: int
    commission_estimated: int
    commission_validated: int
    commission_paid: int


class UpdateProfileParam(SchemaBase):
    agency_name: str | None = Field(default=None, max_length=160)
    zone: str | None = Field(default=None, max_length=160)
    bio: str | None = Field(default=None, max_length=2000)


class CreateDossierParam(SchemaBase):
    property_id: int
    client_name: str = Field(min_length=2, max_length=120)
    client_phone: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=2000)


class UpdateDossierStageParam(SchemaBase):
    stage: DossierStage


class GetDossierDetail(SchemaBase):
    id: int
    property_id: int
    property_title: str
    client_name: str
    client_phone: str | None = None
    stage: DossierStage
    commission_amount: int
    commission_status: CommissionStatus
    note: str | None = None
    created_time: datetime


class UpdateCommissionParam(SchemaBase):
    commission_status: CommissionStatus
    commission_amount: int | None = Field(default=None, ge=0, le=100_000_000_000)


# --- Signalements ------------------------------------------------------------
class CreateReportParam(SchemaBase):
    reason: ReportReason
    details: str | None = Field(default=None, max_length=2000)


class ResolveReportParam(SchemaBase):
    status: ReportStatus
    resolution_note: str | None = Field(default=None, max_length=2000)
    # Si vrai, l'annonce est retirée du catalogue.
    unpublish: bool = False


class GetReportDetail(SchemaBase):
    id: int
    property_id: int
    property_title: str
    reason: ReportReason
    details: str | None = None
    status: ReportStatus
    resolution_note: str | None = None
    reporter_name: str | None = None
    created_time: datetime


# --- Abonnements -------------------------------------------------------------
class PlanDetail(SchemaBase):
    code: SubscriptionPlan
    name: str
    price_monthly: int
    max_active_listings: int | None = None
    description: str


class CreateSubscriptionParam(SchemaBase):
    plan: SubscriptionPlan
    payment_reference: str | None = Field(default=None, max_length=120)


class SubscriptionDecisionParam(SchemaBase):
    admin_note: str | None = Field(default=None, max_length=2000)
    months: int = Field(default=1, ge=1, le=24)


class GetSubscriptionDetail(SchemaBase):
    id: int
    plan: SubscriptionPlan
    status: SubscriptionStatus
    amount: int
    payment_reference: str | None = None
    requested_at: datetime
    activated_at: datetime | None = None
    expires_at: datetime | None = None
    # Vrai si la demande attend depuis plus longtemps que le délai promis.
    is_overdue: bool = False
    admin_note: str | None = None
    subscriber_name: str | None = None
    subscriber_phone: str | None = None


# --- Administration ----------------------------------------------------------
class SetRoleParam(SchemaBase):
    role: str = Field(pattern='^(user|collaborateur|agent_terrain|admin)$')


class SetCertificationParam(SchemaBase):
    is_certified: bool


class GetMemberDetail(SchemaBase):
    id: int
    name: str
    phone: str | None = None
    roles: list[str]
    is_certified: bool = False
    status: bool
    join_time: datetime | None = None
