"""
Schémas Pydantic du domaine « EstoraCI ».

Conventions (identiques au domaine Faith) :
- `XBase`     : champs communs partagés.
- `XCreate`   : données reçues pour créer une ressource.
- `XUpdate`   : données reçues pour une mise à jour partielle (champs Optional).
- `XResponse` : données renvoyées, avec `model_config = ConfigDict(from_attributes=True)`.

Les `*Response` contiennent des champs calculés (`price_per_m2`, `is_favorite`,
`documents_count`...) construits par la couche service (`estora_service.py`).
"""
import datetime
import uuid
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

PropertyKind = Literal["terrain", "maison"]
DocumentType = Literal[
    "acd", "titre_foncier", "attestation_villageoise", "lettre_attribution", "autre"
]
LegalStatus = Literal["verifie", "en_cours", "non_verifie"]
PropertyStatus = Literal["brouillon", "en_verification", "publie", "rejete", "vendu"]
VisitMode = Literal["physique", "video_whatsapp"]
VisitStatus = Literal["demandee", "confirmee", "effectuee", "annulee"]
DossierStage = Literal[
    "contact", "visite_planifiee", "visite_effectuee", "offre", "notaire",
    "vendu", "abandonne",
]
CommissionStatus = Literal["estimee", "validee", "payee"]
ReportReason = Literal[
    "indisponible", "informations_fausses", "bien_inexistant", "arnaque", "autre"
]
ReportStatus = Literal["ouvert", "traite", "rejete"]
SubscriptionPlan = Literal["starter", "pro", "agence"]
SubscriptionStatus = Literal["en_attente", "active", "expiree", "annulee"]
EstoraRole = Literal["acheteur", "collaborateur", "agent_terrain", "admin"]


# ---------------------------------------------------------------------------
# Collaborateur (vue allégée, intégrée dans la fiche d'un bien)
# ---------------------------------------------------------------------------
class CollaboratorMini(BaseModel):
    id: uuid.UUID
    username: str
    full_name: str
    avatar_url: Optional[str] = None
    role: Optional[str] = None
    is_certified: bool = False
    sales_count: int = 0
    phone: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# BIENS
# ---------------------------------------------------------------------------
class PropertyBase(BaseModel):
    title: str = Field(..., min_length=5, max_length=255)
    description: str = Field("", max_length=5000)
    kind: PropertyKind
    price: int = Field(..., gt=0, description="Prix en FCFA (entier).")
    area_m2: int = Field(..., gt=0, le=10_000_000)
    commune: str = Field(..., min_length=2, max_length=120)
    quartier: str = Field(..., min_length=2, max_length=120)
    bedrooms: Optional[int] = Field(None, ge=0, le=50)
    document_type: DocumentType = "autre"
    features: List[str] = Field(default_factory=list, max_length=20)


class PropertyCreate(PropertyBase):
    pass


class PropertyUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=5, max_length=255)
    description: Optional[str] = Field(None, max_length=5000)
    price: Optional[int] = Field(None, gt=0)
    area_m2: Optional[int] = Field(None, gt=0, le=10_000_000)
    commune: Optional[str] = Field(None, min_length=2, max_length=120)
    quartier: Optional[str] = Field(None, min_length=2, max_length=120)
    bedrooms: Optional[int] = Field(None, ge=0, le=50)
    document_type: Optional[DocumentType] = None
    features: Optional[List[str]] = None
    photos: Optional[List[str]] = None


class PropertyResponse(PropertyBase):
    id: uuid.UUID
    transaction: str = "vente"
    price_per_m2: int = 0
    legal_status: LegalStatus = "non_verifie"
    status: PropertyStatus = "en_verification"
    verified_at: Optional[datetime.datetime] = None
    verification_note: Optional[str] = None
    photos: List[str] = Field(default_factory=list)
    is_favorite: bool = False
    documents_count: int = 0
    created_at: datetime.datetime
    collaborator: CollaboratorMini

    model_config = ConfigDict(from_attributes=True)


class FavoriteToggleResponse(BaseModel):
    is_favorite: bool


# --- Justificatifs ---
class DocumentResponse(BaseModel):
    id: uuid.UUID
    doc_type: str
    file_name: str
    file_url: str
    size_bytes: int = 0
    created_at: datetime.datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# VISITES
# ---------------------------------------------------------------------------
class VisitCreate(BaseModel):
    property_id: uuid.UUID
    mode: VisitMode = "physique"
    scheduled_at: datetime.datetime
    note: Optional[str] = Field(None, max_length=1000)


class VisitStatusUpdate(BaseModel):
    status: VisitStatus


class VisitResponse(BaseModel):
    id: uuid.UUID
    property_id: uuid.UUID
    property_title: str
    mode: VisitMode
    scheduled_at: datetime.datetime
    status: VisitStatus
    note: Optional[str] = None
    requester_name: Optional[str] = None
    created_at: datetime.datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# ESPACE COLLABORATEUR
# ---------------------------------------------------------------------------
class DashboardResponse(BaseModel):
    published_count: int = 0
    pending_count: int = 0
    visits_count: int = 0
    active_dossiers: int = 0
    commission_estimated: int = 0   # FCFA
    commission_validated: int = 0   # FCFA


class DossierCreate(BaseModel):
    property_id: uuid.UUID
    client_name: str = Field(..., min_length=2, max_length=160)
    client_phone: Optional[str] = Field(None, max_length=32)


class DossierStageUpdate(BaseModel):
    stage: DossierStage


class DossierResponse(BaseModel):
    id: uuid.UUID
    client_name: str
    client_phone: Optional[str] = None
    property_id: uuid.UUID
    property_title: str
    stage: DossierStage
    commission_amount: int = 0
    commission_status: CommissionStatus = "estimee"
    updated_at: datetime.datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# ADMINISTRATION
# ---------------------------------------------------------------------------
class VerificationDecision(BaseModel):
    """Décision de l'équipe de vérification sur une annonce."""
    status: Literal["publie", "rejete"]
    legal_status: LegalStatus
    note: Optional[str] = Field(None, max_length=2000)


class CommissionUpdate(BaseModel):
    commission_status: Literal["validee", "payee"]
    commission_amount: Optional[int] = Field(None, ge=0)


class CertificationUpdate(BaseModel):
    is_certified: bool
    whatsapp_phone: Optional[str] = Field(None, max_length=32)
    zone: Optional[str] = Field(None, max_length=120)


class RoleUpdateRequest(BaseModel):
    role: EstoraRole


class AdminUserResponse(BaseModel):
    id: uuid.UUID
    username: str
    email: str
    full_name: str
    role: Optional[str] = None
    is_active: bool = True
    is_certified: bool = False

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# SIGNALEMENTS
# ---------------------------------------------------------------------------
class ReportCreate(BaseModel):
    reason: ReportReason
    details: Optional[str] = Field(None, max_length=2000)


class ReportResolution(BaseModel):
    status: Literal["traite", "rejete"]
    resolution_note: Optional[str] = Field(None, max_length=2000)
    # Si vrai, l'annonce est retirée du catalogue (repasse « rejete »).
    unpublish: bool = False


class ReportResponse(BaseModel):
    id: uuid.UUID
    property_id: uuid.UUID
    property_title: str
    reason: ReportReason
    details: Optional[str] = None
    status: ReportStatus
    resolution_note: Optional[str] = None
    reporter_name: Optional[str] = None
    created_at: datetime.datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# ABONNEMENTS
# ---------------------------------------------------------------------------
class PlanResponse(BaseModel):
    code: SubscriptionPlan
    name: str
    price_monthly: int            # FCFA
    max_active_listings: Optional[int] = None   # None = illimité
    description: str


class SubscriptionCreate(BaseModel):
    plan: SubscriptionPlan
    # Référence du paiement (Mobile Money, virement) fournie par le client.
    payment_reference: Optional[str] = Field(None, max_length=120)


class SubscriptionResponse(BaseModel):
    id: uuid.UUID
    plan: SubscriptionPlan
    status: SubscriptionStatus
    amount: int
    payment_reference: Optional[str] = None
    requested_at: datetime.datetime
    activated_at: Optional[datetime.datetime] = None
    expires_at: Optional[datetime.datetime] = None
    # Vrai si la demande attend depuis plus de 48 h (engagement de service).
    is_overdue: bool = False
    admin_note: Optional[str] = None
    subscriber_name: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class SubscriptionDecision(BaseModel):
    admin_note: Optional[str] = Field(None, max_length=2000)
    months: int = Field(1, ge=1, le=24)
