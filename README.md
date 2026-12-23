# EstoraCI — API (FastAPI)

Backend de l'application EstoraCI : achat et vente de terrains et de maisons
vérifiés en Côte d'Ivoire. Construit sur le même socle que FOODY (style
shaapi) : FastAPI, PostgreSQL, Redis, MinIO, migrations Alembic.

## Démarrer en local

```bash
./docker-run.sh build     # construire l'image
./docker-run.sh up        # démarrer l'API, PostgreSQL, Redis et MinIO
./docker-run.sh api-logs  # suivre les logs (les codes WhatsApp y apparaissent en dev)
```

- API : http://localhost:8003
- Documentation interactive : http://localhost:8003/api/v1/docs
- PostgreSQL : `localhost:5434` · console MinIO : http://localhost:9011

Au premier démarrage, les migrations sont appliquées puis des comptes et des
biens de démonstration sont créés (en `dev` uniquement).

Autres commandes : `down`, `restart-api`, `shell`, `db`, `redis`, `migrate`,
`makemigrations "message"`, `ps`.

### Se connecter en local

La connexion se fait par numéro WhatsApp et code à 6 chiffres. En `dev`, sans
`GOWA_URL`, le code n'est pas envoyé : il est écrit dans les logs de l'API.

| Numéro | Rôle |
| --- | --- |
| 0700000001 | Administrateur, code fixe `246810` (réglé dans `.env`, sans WhatsApp) |
| 0700000002 | Collaboratrice certifiée (Aya Koné) |
| 0700000003 | Agent terrain |
| 0700000004 | Acheteuse |

## Ce que fait l'API

Toutes les routes sont sous `/api/v1` et répondent `{"code", "msg", "data"}`.

| Domaine | Routes | Accès |
| --- | --- | --- |
| Connexion | `POST /auth/whatsapp/request-otp`, `POST /auth/whatsapp/verify-otp`, `POST /auth/refresh`, `GET`/`PATCH /auth/me`, `POST /auth/logout` | public, puis connecté |
| Catalogue | `GET /properties` (filtres commune, type, titre, vérifié, prix, surface), `GET /properties/{id}` | public |
| Photos | `GET /media/properties/...` | public |
| Favoris, signalement | `POST /properties/{id}/favorite`, `POST /properties/{id}/report` | connecté |
| Publication | `POST`/`PUT`/`DELETE /properties`, `POST /properties/{id}/photos`, `POST`/`GET /properties/{id}/documents`, `GET .../documents/{doc}/download` | collaborateur (propriétaire) |
| Visites | `POST /visits`, `GET /visits`, `GET /visits?received=true`, `PUT /visits/{id}/status` | connecté |
| Espace pro | `POST /collaborator/join`, `GET /collaborator/dashboard`, `/properties`, `/dossiers`, `PUT /collaborator/dossiers/{id}/stage`, `GET /collaborator/plans`, `GET`/`POST /collaborator/subscriptions` | collaborateur |
| Back-office | `/backoffice/properties/pending`, `/properties/{id}/verification`, `/reports`, `/subscriptions`, `/dossiers/{id}/commission`, `/members` | administrateur |

### Règles métier

- Seules les annonces `publie` sont visibles du public. Une annonce non publiée
  répond 404 à tout autre que son propriétaire et l'administration.
- Toute annonce soumise part en vérification. Seul un administrateur la publie
  ou déclare son titre « vérifié » ; un rejet doit être motivé par écrit.
- Une annonce publiée modifiée par son auteur repasse en vérification.
- Un dossier passé à `vendu` retire le bien du catalogue.
- La commission estimée est calculée par le serveur (`ESTORA_COMMISSION_RATE`,
  2 % par défaut, hypothèse à valider) et ne se valide que sur un dossier vendu.
- Un signalement d'annonce est traité par l'administration, qui peut retirer
  l'annonce avec un motif.
- Une demande d'abonnement restée plus de 48 h sans activation est marquée
  `is_overdue` dans le back-office.

### Abonnements

Les revenus viennent des abonnements des entreprises qui publient. La grille
(Essentiel 10 000, Pro 20 000, Premium 50 000 FCFA par mois) est une
**hypothèse à valider**, définie dans
`backend/app/client/service/estora_service.py`. Tant que
`ESTORA_ENFORCE_SUBSCRIPTION=false`, publier ne demande pas d'abonnement. Le
paiement n'est pas intégré : l'administrateur active l'abonnement après avoir
constaté le paiement.

## Sécurité

- **Connexion sans mot de passe** : code à usage unique, 5 essais, 10 minutes,
  5 envois par numéro et par heure.
- **Administrateur à code fixe** : `ADMIN_ACCESS_CODES` ouvre une connexion
  sans WhatsApp ; 5 erreurs bloquent le numéro une heure.
- **Rôles** : tout nouveau compte est `user` (acheteur). `collaborateur` ouvre
  l'espace pro ; la certification et le rôle `admin` ne se donnent que depuis
  le back-office ou `ADMIN_PHONES`.
- **Justificatifs fonciers** : stockés dans un bucket MinIO privé, jamais dans
  celui des photos. Lisibles uniquement par le propriétaire de l'annonce et
  l'administration, par une route authentifiée.
- **Fichiers envoyés** : 10 Mo maximum, type vérifié sur le contenu réel et non
  sur l'extension, nom de stockage généré par le serveur.
- **Production** : l'API refuse de démarrer avec une clé JWT, un mot de passe
  PostgreSQL ou MinIO par défaut, ou sans `TRUSTED_HOSTS`. L'image tourne avec
  un utilisateur non root.

## Branches et déploiement

| Branche | Rôle |
| --- | --- |
| `local` | Développement. `docker-compose.yml` construit l'image sur la machine. |
| `prod` | Production. Chaque push déclenche `.github/workflows/build.yml`, qui publie `ghcr.io/shalom-302/estora:latest`. |

Mise en production sur Dokploy :

1. `git checkout prod && git merge local && git push origin prod`, puis attendre
   la fin du workflow dans l'onglet Actions.
2. Sur le VPS, une seule fois : `docker network create whatsapp-shared-network`
   (déjà présent si FOODY tourne).
3. Dans Dokploy, créer un service Compose sur `compose.image.yml` et coller les
   variables de `.env.prod.template` dans l'onglet Environment.
4. Router le domaine `estora.kortex.sbs` vers le service `api`, port 8000.
5. Si le paquet GHCR est privé, ajouter le registre `ghcr.io` dans Dokploy avec
   un jeton GitHub `read:packages`.
6. Renseigner `ADMIN_ACCESS_CODES={"07XXXXXXXX":"XXXXXX"}` (numéro et code de 6
   à 8 chiffres choisis par vous), déployer, puis se connecter dans
   l'application avec ce numéro et ce code : le compte est administrateur,
   sans WhatsApp. Les autres comptes reçoivent leur code sur WhatsApp.

## Faire évoluer le schéma

```bash
./docker-run.sh makemigrations "ajout du champ X"   # génère la migration
./docker-run.sh migrate                             # l'applique
```

Les migrations sont appliquées automatiquement à chaque démarrage du
conteneur, en local comme en production.
