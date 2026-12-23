from enum import Enum
from enum import IntEnum as SourceIntEnum
from typing import Type


class _EnumBase:
    @classmethod
    def get_member_keys(cls: Type[Enum]) -> list[str]:
        return [name for name in cls.__members__.keys()]

    @classmethod
    def get_member_values(cls: Type[Enum]) -> list:
        return [item.value for item in cls.__members__.values()]


class IntEnum(_EnumBase, SourceIntEnum):
    """Integer Enum"""

    pass


class StrEnum(_EnumBase, str, Enum):
    """String Enum"""

    pass



class LoginLogStatusType(IntEnum):
    """Login Log Status"""

    fail = 0
    success = 1



class StatusType(IntEnum):
    """Status Type"""

    disable = 0
    enable = 1


class MethodType(StrEnum):
    """Request method"""

    GET = 'GET'
    POST = 'POST'
    PUT = 'PUT'
    DELETE = 'DELETE'
    PATCH = 'PATCH'
    OPTIONS = 'OPTIONS'


class OperaLogCipherType(IntEnum):
    """Operation log encryption type"""

    aes = 0
    md5 = 1
    itsdangerous = 2
    plan = 3

class RoleDataScopeType(IntEnum):
    """Data range"""

    all = 1
    custom = 2


class User_job_status(Enum):
    OPEN_TO_WORK = "open_to_work" #Disponible pour un emploi ou des opportunités professionnelles.
    EMPLOYED = "employed" #Actuellement employé.
    NOT_LOOKING = "not_looking" #Pas à la recherche d'opportunités pour le moment.
    AVAILABLE_FOR_FREELANCE = "available_for_freelance" #Disponible pour des missions freelance ou des contrats à court terme.
    ON_LEAVE = "on_leave" #En congé ou indisponible pour une période définie.
    LOOKING_FOR_INTERNSHIP = "looking_for_internship" #Recherche activement un stage ou une opportunité d'apprentissage.
    OPEN_TO_COLLABORATION = "open_to_collaboration" #Ouvert à des collaborations ou des projets en partenariat.
    HIRED = "hired" #A trouvé un emploi ou est actuellement employé.

class Role(Enum):
    USER = "user"          # acheteur (rôle par défaut de tout nouveau compte)
    ADMIN = "admin"
    COLLABORATEUR = "collaborateur"
    AGENT_TERRAIN = "agent_terrain"
    MENTOR = "mentor"
    COMPANY = "company"

class Appointment_status(Enum):
    WAITING_FOR_PAYMENT = "waiting_for_payment"
    PENDING = "pending"
    CANCELED = "canceled"
    DONE = "done"

class Payment_type(Enum):
    PAYIN = "payin"
    PAYOUT = "payout"
    
class Contract_type(Enum):
    CDI = "cdi"  # Contrat à Durée Indéterminée (CDI).
    CDD = "cdd"  # Contrat à Durée Déterminée (CDD).

class Collab_invitation_status_type(Enum):
    WAITING_FOR_RESPONSE = "waiting_for_response"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    CANCELED = "canceled"
    
class Collab_invitation_type(Enum):
    COLLABORATOR = "collaborator"
    RECRUTMENT = "recrutment"

class Program_follow_request_status(Enum):
    PENDING = "pending"
    WAITING_FOR_PAYMENT = "waiting_for_payment"
    PAID = "paid"
    CANCELED = "canceled"

    
class Week_task_status(Enum):
    IN_REVIEW = "in_review"
    COMPLETED = "completed"
    PENDING = "pending"
    REJECTED = "rejected"

class Mentor_request_status(Enum):
    PENDING = "Pending"
    APPROVED = "Approved"
    REJECTED = "Rejected"

class Transaction_status(Enum):
    PENDING = "pending"
    SUCCESSFULLY = "successfully"
    CANCELED = "canceled"
    
class Secure_token_type(Enum):
    RESET_PWD = "reset_pwd"
    VERIFY_ACCOUNT = "verif_account"
    UPDATE_EMAIL = "update_email"
    
class Waiting_queue_filter_type(Enum):
    COURSE = "course"
    PROGRAM = "program"

class Reason_type(Enum):
    COMPANY = "company"
    USER = "user"

class OrderStatus(StrEnum):
    """Shop order lifecycle (see ORDER_STATUS_TRANSITIONS)."""

    PENDING = 'pending'                    # En attente
    CONFIRMED = 'confirmed'                # Confirmée
    PREPARING = 'preparing'                # En préparation
    READY = 'ready'                        # Prête
    OUT_FOR_DELIVERY = 'out_for_delivery'  # En livraison
    DELIVERED = 'delivered'                # Livrée
    CANCELLED = 'cancelled'                # Annulée


# Allowed moves for the back-office. A pickup order goes READY -> DELIVERED.
ORDER_STATUS_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PENDING: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.PREPARING, OrderStatus.CANCELLED},
    OrderStatus.PREPARING: {OrderStatus.READY, OrderStatus.CANCELLED},
    OrderStatus.READY: {OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED, OrderStatus.CANCELLED},
    OrderStatus.OUT_FOR_DELIVERY: {OrderStatus.DELIVERED, OrderStatus.CANCELLED},
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
}


class DeliveryMethod(StrEnum):
    DELIVERY = 'delivery'  # Livraison
    PICKUP = 'pickup'      # Retrait


class PaymentMethod(StrEnum):
    CASH = 'cash'                  # Paiement à la livraison / au retrait
    MOBILE_MONEY = 'mobile_money'


class PaymentStatus(StrEnum):
    PENDING = 'pending'
    PAID = 'paid'
    FAILED = 'failed'
    REFUNDED = 'refunded'



# --- Domaine EstoraCI -------------------------------------------------------
class PropertyKind(StrEnum):
    TERRAIN = 'terrain'
    MAISON = 'maison'


class PropertyStatus(StrEnum):
    BROUILLON = 'brouillon'
    EN_VERIFICATION = 'en_verification'
    PUBLIE = 'publie'
    REJETE = 'rejete'
    VENDU = 'vendu'


class LegalStatus(StrEnum):
    VERIFIE = 'verifie'
    EN_COURS = 'en_cours'
    NON_VERIFIE = 'non_verifie'


class DocumentType(StrEnum):
    ACD = 'acd'
    TITRE_FONCIER = 'titre_foncier'
    ATTESTATION_VILLAGEOISE = 'attestation_villageoise'
    LETTRE_ATTRIBUTION = 'lettre_attribution'
    AUTRE = 'autre'


class JustificatifType(StrEnum):
    """Pièce jointe à une annonce pour sa vérification (jamais publique)."""

    ACD = 'acd'
    TITRE_FONCIER = 'titre_foncier'
    ATTESTATION_VILLAGEOISE = 'attestation_villageoise'
    LETTRE_ATTRIBUTION = 'lettre_attribution'
    PLAN = 'plan'
    PIECE_IDENTITE = 'piece_identite'
    AUTRE = 'autre'


class VisitKind(StrEnum):
    PHYSIQUE = 'physique'
    VIDEO_WHATSAPP = 'video_whatsapp'


class VisitStatus(StrEnum):
    DEMANDEE = 'demandee'
    CONFIRMEE = 'confirmee'
    EFFECTUEE = 'effectuee'
    ANNULEE = 'annulee'


class DossierStage(StrEnum):
    CONTACT = 'contact'
    VISITE_PLANIFIEE = 'visite_planifiee'
    VISITE_EFFECTUEE = 'visite_effectuee'
    OFFRE = 'offre'
    NOTAIRE = 'notaire'
    VENDU = 'vendu'
    ABANDONNE = 'abandonne'


class CommissionStatus(StrEnum):
    ESTIMEE = 'estimee'
    VALIDEE = 'validee'
    PAYEE = 'payee'


class ReportReason(StrEnum):
    INDISPONIBLE = 'indisponible'
    INFORMATIONS_FAUSSES = 'informations_fausses'
    BIEN_INEXISTANT = 'bien_inexistant'
    ARNAQUE = 'arnaque'
    AUTRE = 'autre'


class ReportStatus(StrEnum):
    OUVERT = 'ouvert'
    TRAITE = 'traite'
    REJETE = 'rejete'


class SubscriptionPlan(StrEnum):
    ESSENTIEL = 'essentiel'
    PRO = 'pro'
    PREMIUM = 'premium'


class SubscriptionStatus(StrEnum):
    EN_ATTENTE = 'en_attente'
    ACTIVE = 'active'
    EXPIREE = 'expiree'
    ANNULEE = 'annulee'
