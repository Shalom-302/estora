"""Vitrine de démonstration (POC) : deux collaborateurs FICTIFS et douze biens
soumis à vérification, avec photos, pour dérouler le parcours complet
« publication -> validation par l'administrateur -> catalogue ».

- Activée par SEED_SHOWCASE=true (idempotent), retirée par SEED_SHOWCASE=purge.
- Les comptes fictifs portent un identifiant non numérique à la place du
  numéro : personne ne peut s'y connecter, la connexion n'acceptant que de
  vrais numéros.
- Les justificatifs joints sont des images marquées « SPÉCIMEN ».
"""
import io
from pathlib import Path

from sqlalchemy import select

ASSETS = Path(__file__).parent / 'seed_assets' / 'showcase'

ACCOUNTS = [
    {'phone': 'demo-aya-kone', 'full_name': 'Aya Koné', 'agency': 'Koné Immobilier', 'zone': 'Cocody, Riviera, Assinie',
     'bio': "Agence spécialisée dans les villas de standing à Cocody et sur le littoral.", 'plan': 'premium'},
    {'phone': 'demo-koffi-yao', 'full_name': 'Koffi Yao', 'agency': 'Yao Foncier', 'zone': 'Bingerville, Grand-Bassam, Anyama',
     'bio': "Apporteur d'affaires foncier : terrains lotis et villas familiales.", 'plan': 'pro'},
]

# owner : index dans ACCOUNTS. Prix en FCFA, annonces fictives.
PROPERTIES = [
    dict(owner=0, title='Villa contemporaine 5 pièces avec piscine', kind='maison', price=450_000_000, surface_m2=800,
         commune='Cocody', quartier='Riviera Golf', bedrooms=4, bathrooms=5, document_type='titre_foncier',
         latitude=5.3364, longitude=-3.9580,
         features=['Piscine', 'Jardin paysager', 'Garage 3 voitures', 'Groupe électrogène', 'Dépendance', 'Gardiennage 24 h/24'],
         description=("Villa contemporaine sur deux niveaux, livrée en 2024, dans une voie privée de la Riviera Golf. "
                      "Séjour double de 70 m² ouvert sur la terrasse et la piscine, cuisine équipée avec arrière-cuisine, "
                      "quatre suites dont une suite parentale de 45 m² avec dressing. Dépendance pour le personnel, "
                      "forage, groupe électrogène de 60 kVA. À 5 minutes du Lycée français et de l'ambassade des États-Unis."),
         photos=['1613977257363-707ba9348227', '1613977257365-aaae5a9817ff', '1631679706909-1844bbd07221',
                 '1617228069096-4638a7ffc906', '1616594039964-ae9021a400a0']),
    dict(owner=0, title="Villa d'architecte avec piscine à débordement", kind='maison', price=380_000_000, surface_m2=1000,
         commune='Assinie-Mafia', quartier='Bord de lagune', bedrooms=4, bathrooms=4, document_type='acd',
         latitude=5.1290, longitude=-3.2870,
         features=['Piscine à débordement', 'Accès lagune', 'Ponton privé', 'Terrasse panoramique', 'Climatisation'],
         description=("Villa d'architecte les pieds dans la lagune, à 1 h 30 d'Abidjan. Grandes baies vitrées, séjour "
                      "cathédrale, quatre chambres avec salle d'eau, piscine à débordement face au coucher du soleil. "
                      "Ponton privé pour bateau. Idéale en résidence secondaire ou en location saisonnière."),
         photos=['1580587771525-78b9dba3b914', '1583847268964-b28dc8f51f92', '1600489000022-c2086d79f9d4']),
    dict(owner=0, title='Villa de standing 6 pièces, piscine et jardin', kind='maison', price=320_000_000, surface_m2=700,
         commune='Cocody', quartier="Riviera 4, M'Badon", bedrooms=5, bathrooms=5, document_type='acd',
         latitude=5.3260, longitude=-3.9480,
         features=['Piscine', 'Jardin', 'Double séjour', 'Cuisine équipée', 'Garage 2 voitures', 'Forage'],
         description=("Villa de standing aux lignes épurées, à 300 m de la lagune. Double séjour avec cheminée "
                      "décorative, cuisine entièrement équipée, cinq chambres climatisées. Piscine de 12 m, jardin "
                      "arboré, garage fermé pour deux véhicules. Quartier résidentiel calme et sécurisé."),
         photos=['1613490493576-7fde63acd811', '1598928506311-c55ded91a20c', '1556911220-bff31c812dba',
                 '1616486029423-aaa4789e8c9a']),
    dict(owner=0, title='Résidence haut standing avec piscine', kind='maison', price=275_000_000, surface_m2=900,
         commune='Cocody', quartier='Deux-Plateaux Vallon', bedrooms=4, bathrooms=4, document_type='titre_foncier',
         latitude=5.3720, longitude=-3.9990,
         features=['Piscine', 'Pool house', 'Baies vitrées', 'Domotique', 'Parking 4 voitures'],
         description=("Résidence de plain-pied ouverte sur une piscine et un pool house, au cœur du Vallon. "
                      "Volumes généreux, lumière traversante, quatre suites. Proche des commerces de la rue des Jardins."),
         photos=['1706808849780-7a04fbac83ef', '1582268611958-ebfd161ef9cf', '1670589953882-b94c9cb380f5']),
    dict(owner=0, title='Duplex moderne 4 pièces', kind='maison', price=165_000_000, surface_m2=400,
         commune='Cocody', quartier='Angré 8e tranche', bedrooms=3, bathrooms=3, document_type='acd',
         latitude=5.4010, longitude=-3.9760,
         features=['Toit-terrasse', 'Balcons', 'Cuisine américaine', 'Parking 2 voitures'],
         description=("Duplex neuf à l'architecture contemporaine, à deux pas du CHU d'Angré. Séjour avec cuisine "
                      "américaine, trois chambres autonomes, toit-terrasse aménageable. Finitions haut de gamme."),
         photos=['1721815693498-cc28507c0ba2', '1560185893-a55cbc8c57e8']),
    dict(owner=1, title='Villa moderne 5 pièces en cité fermée', kind='maison', price=240_000_000, surface_m2=600,
         commune='Bingerville', quartier='Cité Feh Kessé', bedrooms=4, bathrooms=4, document_type='acd',
         latitude=5.3560, longitude=-3.8850,
         features=['Cité sécurisée', 'Jardin', 'Terrasse', 'Garage', 'Fibre optique'],
         description=("Villa moderne dans une cité fermée et gardée de Bingerville. Séjour lumineux, quatre chambres, "
                      "terrasse à l'étage, jardin. À 20 minutes de la Riviera par le nouveau boulevard."),
         photos=['1686385798007-b14812307040', '1745761320791-5ae142edee8c', '1600596542815-ffad4c1539a9']),
    dict(owner=1, title='Villa familiale 4 pièces avec jardin', kind='maison', price=95_000_000, surface_m2=500,
         commune='Grand-Bassam', quartier='Mockeyville', bedrooms=3, bathrooms=2, document_type='acd',
         latitude=5.2110, longitude=-3.7420,
         features=['Jardin', 'Véranda', 'Garage', 'Proche plage'],
         description=("Villa familiale au toit de tuiles, entourée d'un jardin arboré, à 10 minutes à pied de la plage. "
                      "Séjour, salle à manger, trois chambres, véranda. Quartier calme de Mockeyville."),
         photos=['1688653802629-5360086bf632']),
    dict(owner=1, title='Terrain 500 m² en lotissement viabilisé', kind='terrain', price=22_500_000, surface_m2=500,
         commune='Bingerville', quartier='Feh Kessé extension', document_type='acd',
         latitude=5.3610, longitude=-3.8790,
         features=['Borné', 'Voirie tracée', 'Eau et électricité à proximité', 'Lotissement approuvé'],
         description=("Lot de 500 m² dans un lotissement approuvé, voies tracées et bornes posées. Eau et électricité "
                      "en bordure. Terrain plat, prêt à bâtir, à 5 minutes du carrefour Feh Kessé."),
         photos=['1747854805840-9be7d5e360e6', '1697627903173-e22b6e04734d']),
    dict(owner=0, title="Terrain 600 m² en angle, zone résidentielle", kind='terrain', price=90_000_000, surface_m2=600,
         commune='Cocody', quartier='Riviera Palmeraie', document_type='titre_foncier',
         latitude=5.3690, longitude=-3.9560,
         features=['Angle de rue', 'Clôturé', 'Voie bitumée', 'Titre foncier'],
         description=("Rare terrain d'angle de 600 m² à la Palmeraie, sur voie bitumée. Clôturé, deux façades, "
                      "constructible en R+2. Titre foncier définitif."),
         photos=['1777268209440-296c2bb6facf']),
    dict(owner=1, title='Terrain 1 000 m² vue lagune', kind='terrain', price=12_000_000, surface_m2=1000,
         commune='Jacqueville', quartier='Bord de lagune', document_type='attestation_villageoise',
         latitude=5.2050, longitude=-4.4230,
         features=['Vue lagune', 'Accès piste', 'Cocotiers'],
         description=("Terrain de 1 000 m² en pente douce vers la lagune, à 15 minutes du pont de Jacqueville. "
                      "Attestation villageoise disponible, procédure d'ACD à engager par l'acquéreur."),
         photos=['1626834478854-9b5aefd826fd', '1495107334309-fcf20504a5ab']),
    dict(owner=1, title="Terrain de 2 hectares pour projet immobilier", kind='terrain', price=60_000_000, surface_m2=20000,
         commune='Bonoua', quartier="Route d'Assinie", document_type='lettre_attribution',
         latitude=5.2720, longitude=-3.5960,
         features=['Façade sur route', 'Morcelable', 'Terrain plat'],
         description=("Parcelle de 2 hectares d'un seul tenant, 80 m de façade sur la route d'Assinie. Convient à un "
                      "lotissement, un complexe hôtelier ou une exploitation agricole. Lettre d'attribution."),
         photos=['1653663786108-21ca52a24171', '1494187570835-b188e7f0f26e']),
    dict(owner=1, title='Lot de 300 m² à petit prix', kind='terrain', price=6_500_000, surface_m2=300,
         commune='Anyama', quartier='Ebimpé', document_type='attestation_villageoise',
         latitude=5.4890, longitude=-4.0560,
         features=['Proche stade olympique', 'Accès piste', 'Paiement échelonné possible'],
         description=("Lot de 300 m² à Ebimpé, à 10 minutes du stade olympique. Zone en plein développement. "
                      "Attestation villageoise, paiement échelonné possible sur 6 mois."),
         photos=['1760285878002-f471bbbee583']),
]

# Restent en vérification, pour la démonstration de validation par l'administrateur.
PENDING_TITLES = {
    'Duplex moderne 4 pièces',
    'Terrain de 2 hectares pour projet immobilier',
    'Lot de 300 m² à petit prix',
}
# Titres dont le contrôle est présenté comme terminé.
_VERIFIED_DOCS = {'acd', 'titre_foncier'}


def _publish(prop, spec: dict) -> None:
    """Publie d'office un bien de la vitrine (hors PENDING_TITLES)."""
    from backend.utils.timezone import timezone

    prop.status = 'publie'
    if spec['document_type'] in _VERIFIED_DOCS:
        prop.legal_status = 'verifie'
        prop.verified_at = timezone.now()


_DOC_LABELS = {
    'acd': 'Arrêté de Concession Définitive (ACD)', 'titre_foncier': 'Titre foncier',
    'attestation_villageoise': 'Attestation villageoise', 'lettre_attribution': "Lettre d'attribution",
}


def _specimen(prop: dict, owner_name: str) -> bytes:
    """Image de justificatif clairement marquée SPÉCIMEN (aucune valeur légale)."""
    from PIL import Image, ImageDraw, ImageFont

    def font(size: int):
        try:
            return ImageFont.load_default(size)
        except TypeError:  # ancienne version de Pillow : police fixe
            return ImageFont.load_default()

    import unicodedata

    def plain(text: str) -> str:
        # La police embarquée de Pillow n'a pas les accents.
        text = text.replace('²', '2')
        return unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()

    green, ink, red = (18, 138, 62), (11, 36, 20), (200, 60, 60)
    img = Image.new('RGB', (1000, 1400), 'white')
    d = ImageDraw.Draw(img)
    d.rectangle((30, 30, 970, 1370), outline=green, width=6)
    d.rectangle((30, 30, 970, 170), fill=green)
    d.text((70, 62), plain('SPÉCIMEN'), fill='white', font=font(64))
    d.text((520, 84), plain('Document de démonstration'), fill='white', font=font(30))
    d.text((70, 230), plain(_DOC_LABELS.get(prop['document_type'], 'Justificatif')), fill=ink, font=font(44))
    y = 360
    for label, value in (
        ('Bien', prop['title']), ('Localisation', f"{prop['quartier']}, {prop['commune']}"),
        ('Superficie', f"{prop['surface_m2']} m²"), ('Annonceur', owner_name),
    ):
        d.text((70, y), plain(label), fill=(110, 125, 115), font=font(26))
        d.text((70, y + 36), plain(value), fill=ink, font=font(34))
        y += 120
    d.line((70, y + 10, 930, y + 10), fill=(210, 225, 214), width=2)
    d.text((70, y + 50), plain('Ce document est fictif. Il illustre le parcours de'), fill=ink, font=font(28))
    d.text((70, y + 90), plain("vérification d'EstoraCI et n'a aucune valeur légale."), fill=ink, font=font(28))
    d.text((180, 1180), plain('S P É C I M E N'), fill=red, font=font(80))
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return buf.getvalue()


async def seed_showcase() -> int:
    from backend.app.client.service import storage_service
    from backend.common.enums import Role as RoleEnum
    from backend.crud.crud_role import role_dao
    from backend.database.db_postgres import async_db_session
    from backend.models import Role, User
    from backend.models.estora import CollaboratorProfile, Property, PropertyDocument, Subscription

    async with async_db_session.begin() as db:
        if await db.scalar(select(User).where(User.phone == ACCOUNTS[0]['phone'])):
            # Vitrine déjà créée : on publie seulement ce qui attend encore et
            # devait l'être d'office, sans toucher aux décisions de l'admin.
            owners = (await db.execute(
                select(User.id).where(User.phone.in_([a['phone'] for a in ACCOUNTS])))).scalars().all()
            waiting = (await db.execute(select(Property).where(
                Property.owner_id.in_(owners), Property.status == 'en_verification'))).unique().scalars().all()
            specs = {sp['title']: sp for sp in PROPERTIES}
            done = 0
            for prop in waiting:
                if prop.title in specs and prop.title not in PENDING_TITLES:
                    _publish(prop, specs[prop.title])
                    done += 1
            print(f'[ok] Vitrine déjà présente : {done} biens publiés d\'office.')
            return 0
        role = await role_dao.get_by_name(db, RoleEnum.COLLABORATEUR.value)
        if role is None:
            role = Role(name=RoleEnum.COLLABORATEUR.value)
            db.add(role)
            await db.flush()
        users = []
        for acc in ACCOUNTS:
            user = User(phone=acc['phone'], full_name=acc['full_name'])
            user.roles.append(role)
            db.add(user)
            await db.flush()
            db.add(CollaboratorProfile(user_id=user.id, agency_name=acc['agency'], zone=acc['zone'], bio=acc['bio']))
            prices = {'essentiel': 10_000, 'pro': 20_000, 'premium': 50_000}
            db.add(Subscription(user_id=user.id, plan=acc['plan'], amount=prices[acc['plan']],
                                payment_reference=f'DEMO-{acc["plan"].upper()}'))
            users.append(user)
        for spec in PROPERTIES:
            data = {k: v for k, v in spec.items() if k not in ('owner', 'photos')}
            owner = users[spec['owner']]
            prop = Property(owner_id=owner.id, legal_status='en_cours', status='en_verification', **data)
            db.add(prop)
            await db.flush()
            keys = []
            for photo in spec['photos']:
                keys.append(await storage_service.store_photo(prop.id, (ASSETS / f'{photo}.jpg').read_bytes(), 'jpg'))
            prop.photos = keys
            if spec['title'] not in PENDING_TITLES:
                _publish(prop, spec)
            content = _specimen(spec, owner.full_name)
            key = await storage_service.store_document(prop.id, content, 'png')
            db.add(PropertyDocument(
                property_id=prop.id, uploaded_by_id=owner.id, doc_type=spec['document_type'],
                file_name=f"{spec['document_type']}-specimen.png", storage_key=key,
                content_type='image/png', size_bytes=len(content),
            ))
    print(f'[ok] Vitrine créée : {len(ACCOUNTS)} collaborateurs fictifs, {len(PROPERTIES) - len(PENDING_TITLES)} biens publiés, {len(PENDING_TITLES)} en vérification.')
    return 0


async def purge_showcase() -> int:
    from backend.app.client.service import storage_service
    from backend.database.db_postgres import async_db_session
    from backend.models import User
    from backend.models.estora import Property

    photo_keys, doc_keys = [], []
    async with async_db_session.begin() as db:
        users = (await db.execute(select(User).where(User.phone.in_([a['phone'] for a in ACCOUNTS])))).unique().scalars().all()
        if not users:
            print('[skip] Aucune vitrine à retirer.')
            return 0
        props = (await db.execute(select(Property).where(Property.owner_id.in_([u.id for u in users])))).scalars().all()
        for prop in props:
            photo_keys += list(prop.photos or [])
            doc_keys += [d.storage_key for d in prop.documents]
            await db.delete(prop)
        await db.flush()
        for user in users:
            await db.delete(user)
    for key in photo_keys:
        await storage_service.delete_photo(key)
    for key in doc_keys:
        await storage_service.delete_document(key)
    print(f'[ok] Vitrine retirée : {len(props)} biens, {len(users)} comptes fictifs.')
    return 0
