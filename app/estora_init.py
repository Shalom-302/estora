"""
Initialisation du domaine « EstoraCI ».

Appelée au démarrage de l'application (voir `main.py`). Quatre étapes,
toutes IDEMPOTENTES (on peut les rejouer à chaque démarrage) :
1. créer les tables `estora_*` si elles n'existent pas encore ;
2. semer les 4 rôles métier ;
3. semer les comptes de démonstration ;
4. semer des biens, visites et dossiers de démonstration (Abidjan et environs).

Les étapes 3 et 4 ne s'exécutent QUE si `ENVIRONMENT=development` : aucun
compte de test à mot de passe connu ne doit exister en production.

Note : on crée UNIQUEMENT les tables Estora (paramètre `tables=`), sans
toucher au schéma géré par les migrations Alembic du boilerplate Kaapi.
"""
import datetime
import os

from app.core.config import settings
from app.core.db import Base, SessionLocal, engine
from app.core.security import get_password_hash
from app.models.estora import (
    ESTORA_TABLES, CollaboratorProfile, Dossier, Property, PropertyFavorite, Visit,
)
from app.plugins.advanced_auth.models import Role, User

# Les 4 rôles du domaine.
ESTORA_ROLES = [
    ("admin", "Administrateur : vérifie les biens, valide les commissions, gère les rôles."),
    ("collaborateur", "Collaborateur : apporteur d'affaires qui publie et suit des biens."),
    ("agent_terrain", "Agent terrain : réalise les visites et collecte les justificatifs."),
    ("acheteur", "Acheteur local ou de la diaspora : recherche, favoris, visites."),
]

# Comptes de démonstration : (username, email, mot de passe, prénom, nom, rôle).
DEMO_USERS = [
    ("admin", "admin@estora.test", "Admin123!", "Équipe", "Vérification", "admin"),
    ("aya", "collaborateur@estora.test", "Collab123!", "Aya", "Koné", "collaborateur"),
    ("kouadio", "agent@estora.test", "Agent123!", "Kouadio", "Yao", "agent_terrain"),
    ("mariam", "acheteur@estora.test", "Acheteur123!", "Mariam", "Traoré", "acheteur"),
]

# Fiches collaborateur : email → (certifié, WhatsApp, zone).
# Numéros volontairement fictifs (format ivoirien à 10 chiffres).
DEMO_PROFILES = {
    "collaborateur@estora.test": (True, "+2250700000001", "Bingerville · Cocody"),
    "agent@estora.test": (False, "+2250700000002", "Songon · Dabou"),
}

# Biens de démonstration. Clé d'idempotence = le titre.
# (titre, description, type, prix FCFA, surface m², commune, quartier, pièces,
#  type de document, statut juridique, statut d'annonce, équipements, email auteur)
DEMO_PROPERTIES = [
    ("Terrain 600 m² prêt à bâtir",
     "Parcelle plane en lotissement approuvé, à 5 minutes du carrefour Féh Kessé. "
     "Bornage contradictoire réalisé, eau et électricité à proximité.",
     "terrain", 21_000_000, 600, "Bingerville", "Féh Kessé", None,
     "acd", "verifie", "publie",
     ["Lotissement approuvé", "Bornage réalisé", "Eau et électricité à proximité"],
     "collaborateur@estora.test"),
    ("Villa duplex 5 pièces avec jardin",
     "Duplex de 5 pièces sur 400 m² à la Riviera Palmeraie : séjour double, "
     "4 chambres, jardin, garage 2 voitures, dépendance.",
     "maison", 185_000_000, 400, "Cocody", "Riviera Palmeraie", 5,
     "titre_foncier", "verifie", "publie",
     ["Jardin", "Garage 2 voitures", "Dépendance", "Quartier résidentiel"],
     "collaborateur@estora.test"),
    ("Terrain 1 000 m² bord de lagune",
     "Terrain en bord de lagune à Assinie-Mafia, accès par la route des plages. "
     "Idéal résidence secondaire.",
     "terrain", 75_000_000, 1000, "Assinie", "Assinie-Mafia", None,
     "acd", "verifie", "publie",
     ["Bord de lagune", "Accès bitumé", "Zone touristique"],
     "collaborateur@estora.test"),
    ("Villa basse 4 pièces, cour fermée",
     "Villa basse de 4 pièces sur 300 m² à Adjin : 3 chambres, séjour, "
     "cour carrelée et clôture.",
     "maison", 68_000_000, 300, "Bingerville", "Adjin", 4,
     "acd", "verifie", "publie",
     ["Cour fermée", "Clôture", "Compteurs individuels"],
     "collaborateur@estora.test"),
    ("Terrain 500 m² en lotissement approuvé",
     "Parcelle à Songon Kassemblé. Attestation villageoise disponible, "
     "dossier ACD en cours d'instruction.",
     "terrain", 6_500_000, 500, "Songon", "Kassemblé", None,
     "attestation_villageoise", "en_cours", "publie",
     ["Lotissement approuvé", "Dossier ACD en cours"],
     "agent@estora.test"),
    ("Villa 4 pièces à Angré 8e tranche",
     "Villa de 4 pièces vendue par l'intermédiaire d'EstoraCI.",
     "maison", 122_500_000, 350, "Cocody", "Angré 8e tranche", 4,
     "titre_foncier", "verifie", "vendu",
     ["Garage", "Jardin"],
     "collaborateur@estora.test"),
    ("Terrain 800 m² à Mondoukou",
     "Parcelle proche de la plage de Mondoukou. Justificatifs transmis, "
     "en attente de contrôle.",
     "terrain", 32_000_000, 800, "Grand-Bassam", "Mondoukou", None,
     "acd", "en_cours", "en_verification",
     ["Proche plage"],
     "collaborateur@estora.test"),
]


def create_estora_tables() -> None:
    """Crée les tables `estora_*` (sans effet si elles existent déjà)."""
    Base.metadata.create_all(bind=engine, tables=ESTORA_TABLES)


def seed_estora_roles() -> None:
    """Insère les rôles Estora manquants dans la table `auth_role`."""
    db = SessionLocal()
    try:
        for name, description in ESTORA_ROLES:
            if not db.query(Role).filter(Role.name == name).first():
                db.add(Role(name=name, description=description, is_system_role=True))
        db.commit()
    finally:
        db.close()


def seed_demo_users() -> None:
    """Crée les comptes de démonstration et les fiches collaborateur manquants."""
    db = SessionLocal()
    try:
        for username, email, password, first_name, last_name, role_name in DEMO_USERS:
            if db.query(User).filter(User.email == email).first():
                continue  # déjà présent
            role = db.query(Role).filter(Role.name == role_name).first()
            if not role:
                continue  # rôle absent : on ne peut pas créer le compte
            db.add(User(
                username=username,
                email=email,
                hashed_password=get_password_hash(password),
                first_name=first_name,
                last_name=last_name,
                is_active=True,
                is_verified=True,
                role_id=role.id,
                primary_auth_provider="email",
            ))
        db.commit()

        for email, (is_certified, phone, zone) in DEMO_PROFILES.items():
            user = db.query(User).filter(User.email == email).first()
            if not user:
                continue
            exists = db.query(CollaboratorProfile).filter(
                CollaboratorProfile.user_id == user.id
            ).first()
            if not exists:
                db.add(CollaboratorProfile(
                    user_id=user.id, is_certified=is_certified,
                    whatsapp_phone=phone, zone=zone,
                ))
        db.commit()
    finally:
        db.close()


def seed_demo_content() -> None:
    """Sème biens, favoris, visites et dossiers de démonstration.

    Idempotent par élément : un bien n'est créé que si son titre n'existe pas ;
    visites et dossiers ne sont semés que si leur table est encore vide.
    """
    db = SessionLocal()
    try:
        users = {u.email: u for u in db.query(User).filter(
            User.email.in_([u[1] for u in DEMO_USERS])
        ).all()}
        admin = users.get("admin@estora.test")
        aya = users.get("collaborateur@estora.test")
        mariam = users.get("acheteur@estora.test")
        if not aya:
            return  # comptes de démo absents : rien à semer

        now = datetime.datetime.utcnow()
        for i, (title, description, kind, price, area, commune, quartier, bedrooms,
                doc_type, legal_status, status, features, owner_email) in enumerate(DEMO_PROPERTIES):
            if db.query(Property).filter(Property.title == title).first():
                continue
            owner = users.get(owner_email) or aya
            db.add(Property(
                owner_id=owner.id, title=title, description=description, kind=kind,
                price=price, area_m2=area, commune=commune, quartier=quartier,
                bedrooms=bedrooms, document_type=doc_type, legal_status=legal_status,
                status=status, features=features, photos=[],
                verified_at=(now - datetime.timedelta(days=3 + i))
                if legal_status == "verifie" else None,
                verified_by_id=admin.id if (admin and legal_status == "verifie") else None,
                created_at=now - datetime.timedelta(days=i + 1),
            ))
        db.commit()

        props = {p.title: p for p in db.query(Property).all()}
        terrain = props.get("Terrain 600 m² prêt à bâtir")
        duplex = props.get("Villa duplex 5 pièces avec jardin")
        angre = props.get("Villa 4 pièces à Angré 8e tranche")

        if mariam and duplex and db.query(PropertyFavorite).count() == 0:
            db.add(PropertyFavorite(user_id=mariam.id, property_id=duplex.id))

        if mariam and terrain and db.query(Visit).count() == 0:
            db.add(Visit(
                property_id=terrain.id, requester_id=mariam.id, mode="physique",
                scheduled_at=now + datetime.timedelta(days=3), status="confirmee",
                note="Visite avec le géomètre si possible.",
            ))
            if duplex:
                db.add(Visit(
                    property_id=duplex.id, requester_id=mariam.id,
                    mode="video_whatsapp",
                    scheduled_at=now + datetime.timedelta(days=5), status="demandee",
                    note="Acheteuse basée à Paris : visite en vidéo.",
                ))

        if db.query(Dossier).count() == 0:
            if terrain:
                db.add(Dossier(
                    collaborator_id=aya.id, property_id=terrain.id,
                    client_user_id=mariam.id if mariam else None,
                    client_name="Mariam Traoré", client_phone="+2250700000003",
                    stage="visite_planifiee", commission_amount=420_000,
                ))
            if duplex:
                db.add(Dossier(
                    collaborator_id=aya.id, property_id=duplex.id,
                    client_name="Serge N'Guessan", client_phone="+2250700000004",
                    stage="offre", commission_amount=3_700_000,
                ))
            if angre:
                db.add(Dossier(
                    collaborator_id=aya.id, property_id=angre.id,
                    client_name="Fatou Bamba", client_phone="+2250700000005",
                    stage="vendu", commission_amount=2_450_000,
                    commission_status="validee",
                ))
        db.commit()
    finally:
        db.close()


def bootstrap_admin() -> None:
    """Crée le premier administrateur à partir de l'environnement.

    En production il n'existe aucun compte de démonstration : sans cette
    étape, personne ne pourrait vérifier une annonce. Le compte est créé
    une seule fois, à partir de `ESTORA_ADMIN_EMAIL` / `ESTORA_ADMIN_PASSWORD`.
    Un compte existant n'est jamais modifié (ni son mot de passe, ni son rôle).
    """
    email = os.getenv("ESTORA_ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("ESTORA_ADMIN_PASSWORD", "")
    if not email or not password:
        return
    if len(password) < 8:
        print("⚠️ EstoraCI : ESTORA_ADMIN_PASSWORD trop court (8 caractères minimum), admin non créé.")
        return
    db = SessionLocal()
    try:
        if db.query(User).filter(User.email == email).first():
            return
        role = db.query(Role).filter(Role.name == "admin").first()
        if not role:
            return
        username = "admin_" + email.split("@")[0][:40]
        if db.query(User).filter(User.username == username).first():
            return
        db.add(User(
            username=username, email=email,
            hashed_password=get_password_hash(password),
            first_name="Administrateur", last_name="EstoraCI",
            is_active=True, is_verified=True, role_id=role.id,
            primary_auth_provider="email",
        ))
        db.commit()
        print(f"🟢 EstoraCI : compte administrateur {email} créé.")
    finally:
        db.close()


def init_estora() -> None:
    """Point d'entrée unique de l'initialisation EstoraCI."""
    try:
        create_estora_tables()
        seed_estora_roles()
        bootstrap_admin()
        if settings.ENVIRONMENT == "development":
            seed_demo_users()
            seed_demo_content()
        print("🟢 EstoraCI : tables et rôles initialisés"
              + (" (+ données de démo)." if settings.ENVIRONMENT == "development" else "."))
    except Exception as exc:  # noqa: BLE001 — on ne veut pas bloquer le démarrage
        print(f"⚠️ EstoraCI : échec de l'initialisation ({exc}).")
