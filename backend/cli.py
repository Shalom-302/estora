"""Project management commands that run *inside* the api container.

The host ``shaapi`` wrapper invokes these over ``docker compose exec``. For
example ``shaapi auth init`` runs, inside the container::

    python -m backend.cli create-admin --email you@example.com --password ...

Kept on argparse + asyncio (stdlib only) so it has no extra dependency beyond
the backend itself.
"""
from __future__ import annotations

import argparse
import asyncio


async def create_admin(email: str, password: str) -> int:
    """Create an admin user (idempotent) so you can log into Swagger."""
    from backend.app.admin.schema.user import UserRegister
    from backend.common.enums import Role as RoleEnum
    from backend.crud.crud_role import role_dao
    from backend.crud.crud_user import user_dao
    from backend.database.db_postgres import async_db_session
    from backend.models import Role

    async with async_db_session() as db:
        if await user_dao.get_by_email(db, email) is not None:
            print(f"[skip] A user with email {email} already exists.")
            return 0

        # user_dao.add() attaches the admin role *by name*, so make sure it
        # exists first. The Role model has no data_scope column, so we build it
        # directly rather than through CreateRoleParam.
        if await role_dao.get_by_name(db, RoleEnum.ADMIN.value) is None:
            db.add(Role(name=RoleEnum.ADMIN.value))
            await db.flush()

        await user_dao.add(db, UserRegister(email=email, password=password), role_name=RoleEnum.ADMIN.value)
        await db.commit()

    print(f"[ok] Admin user created: {email}")
    print("     Log in at /admin/api/v1/docs with this email and password.")
    return 0


async def promote_admin(phone: str) -> int:
    """Grant the admin role to a WhatsApp customer (they must have logged in once)."""
    from backend.common.enums import Role as RoleEnum
    from backend.core.conf import settings
    from backend.crud.crud_role import role_dao
    from backend.crud.crud_user import user_dao
    from backend.database.db_postgres import async_db_session
    from backend.database.db_redis import redis_client
    from backend.models import Role
    from backend.utils.phone import normalize_phone

    phone = normalize_phone(phone)
    async with async_db_session() as db:
        user = await user_dao.get_by_phone(db, phone)
        if user is None:
            print(f"[error] No account for {phone}: log in once in the app with WhatsApp first.")
            return 1
        role = await role_dao.get_by_name(db, RoleEnum.ADMIN.value)
        if role is None:
            role = Role(name=RoleEnum.ADMIN.value)
            db.add(role)
            await db.flush()
        if any(r.name == RoleEnum.ADMIN.value for r in user.roles):
            print(f"[skip] {phone} is already an admin.")
            return 0
        user.roles.append(role)
        x_id = user.x_id
        await db.commit()

    # The JWT middleware caches the user (and its roles) in Redis.
    await redis_client.delete(f"{settings.JWT_USER_REDIS_PREFIX}:{x_id}")
    print(f"[ok] {phone} is now an admin.")
    return 0


async def seed_demo(if_empty: bool = False) -> int:
    """Comptes et biens de démonstration (développement uniquement, idempotent).

    Refusé hors `dev` : en production aucun compte de démonstration n'existe,
    le premier administrateur vient de ADMIN_PHONES.
    """
    from datetime import timedelta

    from sqlalchemy import func, select

    from backend.common.enums import Role as RoleEnum
    from backend.core.conf import settings
    from backend.crud.crud_role import role_dao
    from backend.crud.crud_user import user_dao
    from backend.database.db_postgres import async_db_session
    from backend.models import Role, User
    from backend.models.estora import CollaboratorProfile, Dossier, Property, Visit
    from backend.utils.timezone import timezone

    if settings.ENVIRONMENT != "dev":
        print("[skip] Demo data is only seeded in dev.")
        return 0

    async with async_db_session() as db:
        if if_empty and await db.scalar(select(func.count(Property.id))):
            print("[skip] Properties already exist.")
            return 0

        roles = {}
        for name in (r.value for r in (RoleEnum.USER, RoleEnum.ADMIN, RoleEnum.COLLABORATEUR, RoleEnum.AGENT_TERRAIN)):
            role = await role_dao.get_by_name(db, name)
            if role is None:
                role = Role(name=name)
                db.add(role)
                await db.flush()
            roles[name] = role

        async def account(phone: str, full_name: str, role: str) -> User:
            user = await user_dao.get_by_phone(db, phone)
            if user is None:
                user = User(phone=phone, full_name=full_name)
                user.roles.append(roles[role])
                db.add(user)
                await db.flush()
            return user

        admin = await account("2250700000001", "Admin EstoraCI", "admin")
        aya = await account("2250700000002", "Aya Koné", "collaborateur")
        agent = await account("2250700000003", "Koffi Yao", "agent_terrain")
        buyer = await account("2250700000004", "Fatou Diallo", "user")

        for user, agency, zone, certified in (
            (aya, "Koné Immobilier", "Cocody, Bingerville", True),
            (agent, None, "Songon, Assinie", False),
        ):
            existing = await db.scalar(select(CollaboratorProfile).where(CollaboratorProfile.user_id == user.id))
            if existing is None:
                db.add(CollaboratorProfile(
                    user_id=user.id, agency_name=agency, zone=zone, is_certified=certified,
                    certified_at=timezone.now() if certified else None,
                ))

        now = timezone.now()

        def prop(owner, title, kind, price, surface, commune, quartier, doc, legal, status, **extra) -> Property:
            p = Property(
                owner_id=owner.id, title=title, kind=kind, price=price, surface_m2=surface,
                commune=commune, quartier=quartier, document_type=doc, legal_status=legal, status=status,
                verified_by_id=admin.id if legal == "verifie" else None,
                verified_at=now if legal == "verifie" else None, **extra,
            )
            db.add(p)
            return p

        terrain_bing = prop(aya, "Terrain 600 m² à Féh Kessé", "terrain", 21_000_000, 600, "Bingerville", "Féh Kessé",
                            "acd", "verifie", "publie", description="Terrain plat, bornage fait, à 5 minutes de la route.",
                            features=["Borné", "Viabilisé", "Accès bitumé"])
        duplex = prop(aya, "Duplex 5 pièces à la Riviera Palmeraie", "maison", 185_000_000, 400, "Cocody",
                      "Riviera Palmeraie", "titre_foncier", "verifie", "publie", bedrooms=4, bathrooms=3,
                      description="Duplex avec jardin et dépendance, quartier résidentiel.",
                      features=["Jardin", "Garage", "Dépendance"])
        prop(agent, "Terrain 1 000 m² à Assinie-Mafia", "terrain", 75_000_000, 1000, "Assinie", "Assinie-Mafia",
             "acd", "verifie", "publie", description="À 300 m de la lagune.", features=["Proche lagune"])
        prop(aya, "Villa 4 pièces à Adjin", "maison", 68_000_000, 300, "Bingerville", "Adjin",
             "acd", "verifie", "publie", bedrooms=3, bathrooms=2, features=["Clôturée"])
        prop(agent, "Terrain 500 m² à Kassemblé", "terrain", 6_500_000, 500, "Songon", "Kassemblé",
             "acd", "en_cours", "publie", description="Dossier ACD en cours de traitement.")
        sold = prop(aya, "Villa 5 pièces à Angré", "maison", 122_500_000, 350, "Cocody", "Angré",
                    "titre_foncier", "verifie", "vendu", bedrooms=4, bathrooms=3)
        prop(agent, "Terrain 400 m² à Mondoukou", "terrain", 12_000_000, 400, "Grand-Bassam", "Mondoukou",
             "attestation_villageoise", "en_cours", "en_verification")
        await db.flush()

        db.add(Visit(property_id=terrain_bing.id, buyer_id=buyer.id, kind="physique",
                     scheduled_at=now + timedelta(days=3), note="Disponible le matin."))
        db.add(Visit(property_id=duplex.id, buyer_id=buyer.id, kind="video_whatsapp",
                     scheduled_at=now + timedelta(days=5), status="confirmee"))
        rate = settings.ESTORA_COMMISSION_RATE
        db.add(Dossier(property_id=terrain_bing.id, collaborator_id=aya.id, client_name="Fatou Diallo",
                       stage="visite_planifiee", commission_amount=round(terrain_bing.price * rate)))
        db.add(Dossier(property_id=duplex.id, collaborator_id=aya.id, client_name="Jean-Marc Kouassi",
                       stage="offre", commission_amount=round(duplex.price * rate)))
        db.add(Dossier(property_id=sold.id, collaborator_id=aya.id, client_name="Mariam Touré",
                       stage="vendu", commission_amount=round(sold.price * rate), commission_status="validee"))
        await db.commit()

    print("[ok] Demo data created. Log in with WhatsApp numbers 0700000001 (admin), 0700000002 (collaborateur),")
    print("     0700000003 (agent terrain), 0700000004 (acheteur): the code is written to the API log in dev.")
    return 0


def storage_init() -> int:
    """Ensure the configured object-storage bucket exists."""
    # Importing the singleton constructs the client, which creates the bucket
    # if it is missing (see MinioStorage.__init__).
    from backend.common.cloud_storage import mstorage
    from backend.core.conf import settings

    bucket = settings.MINIO_BUCKET_NAME
    if not mstorage.client.bucket_exists(bucket):
        mstorage.create_bucket()
        print(f"[ok] Created bucket: {bucket}")
    else:
        print(f"[skip] Bucket already exists: {bucket}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="backend.cli", description="estora project management commands"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ca = sub.add_parser("create-admin", help="Create an admin user")
    ca.add_argument("--email", required=True, help="Admin email (login).")
    ca.add_argument("--password", required=True, help="Admin password.")

    sub.add_parser("storage-init", help="Ensure the object-storage bucket exists")

    pa = sub.add_parser("promote-admin", help="Grant the admin role to a WhatsApp customer")
    pa.add_argument("--phone", required=True, help="WhatsApp number, e.g. 0788016204 or +2250788016204.")

    sub.add_parser("seed-showcase", help="POC showcase: two fictional collaborators and listings awaiting review")
    sub.add_parser("purge-showcase", help="Remove the POC showcase accounts, listings and files")
    sc = sub.add_parser("seed-demo", help="Create demo accounts and properties (dev only)")
    sc.add_argument("--if-empty", action="store_true", help="Do nothing if any property already exists.")

    args = parser.parse_args()
    if args.command == "create-admin":
        return asyncio.run(create_admin(args.email, args.password))
    if args.command == "storage-init":
        return storage_init()
    if args.command == "promote-admin":
        return asyncio.run(promote_admin(args.phone))
    if args.command == "seed-showcase":
        from backend.showcase import seed_showcase
        return asyncio.run(seed_showcase())
    if args.command == "purge-showcase":
        from backend.showcase import purge_showcase
        return asyncio.run(purge_showcase())
    if args.command == "seed-demo":
        return asyncio.run(seed_demo(if_empty=args.if_empty))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
