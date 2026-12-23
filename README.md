# EstoraCI — Backend (FastAPI)

Backend de **EstoraCI**, application d'achat et de vente de terrains et de
maisons en Côte d'Ivoire, construit sur le boilerplate « Kaapi » — même socle
et même découpage que le backend Faith Social. Le domaine métier (biens,
justificatifs fonciers, visites, dossiers clients, commissions, administration)
est ajouté dans `app/` ; l'authentification réutilise le plugin
`advanced_auth` (utilisateur, rôles, JWT).

---

## Prérequis

- **Docker** + **Docker Compose**.
- Le port **8003** libre sur l'hôte (l'API y est exposée ; 8002 reste à Faith).

---

## Lancer le backend — premier run

### 1. Construire et démarrer les conteneurs

```bash
cd estorabackend
docker compose up -d --build
```

Cela démarre l'API (`estora-api`), PostgreSQL (`estora-db`), Redis, Vault, MinIO…
L'API écoute sur **http://localhost:8003**. Le premier build est long : il
installe toutes les dépendances des plugins Kaapi.

```bash
docker compose logs -f api
```

### 2. Créer le schéma de base de données

```bash
docker compose exec api python -m app.create_db
```

Ce script crée **toutes les tables** (auth + plugins + `estora_*`), puis sème
les **4 rôles** et, en développement, les **données de démonstration**. Il est
idempotent.

Voie Alembic, pour une gestion de schéma propre :

```bash
docker compose exec api alembic revision --autogenerate -m "estora schema"
docker compose exec api alembic upgrade head
```

### 3. C'est prêt

- Documentation interactive (Swagger) : **http://localhost:8003/docs**
- Les tables `estora_*` et les rôles sont (re)vérifiés à chaque démarrage par
  `app/estora_init.py`.

---

## Comptes de démonstration

Semés uniquement si `ENVIRONMENT=development`.

| Rôle          | Email                        | Mot de passe    |
|---------------|------------------------------|-----------------|
| Admin         | `admin@estora.test`          | `Admin123!`     |
| Collaborateur | `collaborateur@estora.test`  | `Collab123!`    |
| Agent terrain | `agent@estora.test`          | `Agent123!`     |
| Acheteur      | `acheteur@estora.test`       | `Acheteur123!`  |

Un compte créé via `/auth/register` reçoit toujours le rôle **`acheteur`** :
le boilerplate attribuait `admin` par défaut, ce comportement a été corrigé
dans `app/plugins/advanced_auth/` (le champ `role_id` envoyé par le client est
ignoré). Seul un administrateur promeut un compte en collaborateur.

---

## Domaine Estora — fichiers ajoutés

Découpage **modèle → schéma → CRUD → service → router** :

| Couche   | Fichier(s)                                              |
|----------|---------------------------------------------------------|
| Modèles  | `app/models/estora.py` (SQLAlchemy 2.0 `mapped_column`) |
| Schémas  | `app/schemas/estora.py` (Pydantic v2)                   |
| CRUD     | `app/crud/crud_estora.py` (async)                       |
| Service  | `app/services/estora_service.py` (logique + permissions par rôle) |
| Routers  | `app/routers/{properties,visits,collaborator,admin}.py` |
| Init     | `app/estora_init.py` · `app/create_db.py`               |

Tables préfixées `estora_` ; aucune collision avec les tables des plugins Kaapi.
Les montants sont des entiers en FCFA.

### Endpoints (préfixe global `/api`)

| Méthode | Chemin | Accès |
|---------|--------|-------|
| POST | `/auth/register` · `/auth/login` | public |
| GET | `/auth/me` | authentifié |
| GET | `/properties` (filtres `kind`, `commune`, `document_type`, `q`, `min_price`, `max_price`, `favorites_only`) | authentifié — biens publiés uniquement |
| GET | `/properties/{id}` | authentifié (non publié : auteur ou admin) |
| POST | `/properties` | collaborateur — part en vérification |
| PUT / DELETE | `/properties/{id}` | auteur ou admin |
| POST | `/properties/{id}/favorite` | authentifié |
| POST / GET | `/properties/{id}/documents` | auteur ou admin |
| GET | `/properties/{id}/documents/{doc}/download` | auteur ou admin |
| GET / POST | `/visits` | authentifié |
| PUT | `/visits/{id}/status` | collaborateur du bien, admin ; l'acheteur peut annuler |
| GET | `/collaborator/dashboard` · `/collaborator/properties` · `/collaborator/dossiers` | collaborateur |
| POST | `/collaborator/dossiers` · PUT `/collaborator/dossiers/{id}/stage` | collaborateur |
| GET | `/admin/properties/pending` | admin |
| PUT | `/admin/properties/{id}/verification` | admin |
| PUT | `/admin/dossiers/{id}/commission` | admin |
| GET / PUT | `/admin/users` · `/admin/users/{id}/role` · `/admin/collaborators/{id}/certification` | admin |

### Règles métier à connaître

- **Rien n'est publié sans contrôle.** Un bien soumis est `en_verification` avec
  un statut juridique `en_cours`. Seul un admin le passe à `publie` et déclare
  le titre `verifie`. Une annonce publiée modifiée par son auteur repasse en
  vérification.
- **Les justificatifs sont privés.** Ils sont stockés sous `uploads/estora/`,
  jamais servis en statique ; le téléchargement repasse par les contrôles
  d'accès. Les acheteurs ne voient que le statut juridique et le nombre de pièces.
- **Commission.** Estimée à l'ouverture du dossier (`ESTORA_COMMISSION_RATE`,
  2 % par défaut — hypothèse à valider), validée par un admin une fois le
  dossier `vendu`.

---

### Signalements et abonnements

| Méthode | Route | Rôle | Usage |
| --- | --- | --- | --- |
| POST | `/properties/{id}/report` | connecté | Signaler une annonce (indisponible, fausse, inexistante, arnaque) |
| GET | `/admin/reports` | admin | Signalements ouverts |
| PUT | `/admin/reports/{id}` | admin | Traiter un signalement, retirer l'annonce si besoin |
| GET | `/collaborator/plans` | tous | Formules d'abonnement (grille indicative) |
| GET / POST | `/collaborator/subscriptions` | collaborateur | Mes abonnements, nouvelle demande |
| GET | `/admin/subscriptions` | admin | Demandes en attente, `is_overdue` au-delà de 48 h |
| PUT | `/admin/subscriptions/{id}/activate` · `/cancel` | admin | Activer après paiement, ou annuler |

La grille (Starter 10 000, Pro 20 000, Agence 50 000 FCFA par mois) est une
**hypothèse à valider**, définie dans `app/services/estora_service.py`. Tant que
`ESTORA_ENFORCE_SUBSCRIPTION` vaut `false`, publier ne demande pas d'abonnement.

## Raccourcis : `docker-run.sh`

```bash
./docker-run.sh build        # construire l'image
./docker-run.sh up           # démarrer (API sur http://localhost:8003)
./docker-run.sh init         # tables, rôles et données de démonstration
./docker-run.sh api-logs     # suivre les logs de l'API
./docker-run.sh status       # état des conteneurs
./docker-run.sh check-prod   # valider compose.image.yml
```

## Branches et déploiement

| Branche | Rôle |
| --- | --- |
| `local` | Développement. `docker-compose.yml` construit l'image sur la machine. |
| `prod` | Production. Chaque push déclenche `.github/workflows/docker-image.yml`, qui publie `ghcr.io/shalom-302/estora-api:latest` (et `:sha-<commit>`). |

Mise en production sur Dokploy :

1. Fusionner `local` dans `prod` et pousser : `git checkout prod && git merge local && git push origin prod`.
2. Attendre la fin du workflow dans l'onglet Actions de GitHub.
3. Dans Dokploy, créer un service Compose pointant sur `compose.image.yml`, coller les variables de `.env.prod.template` dans l'onglet Environment, et router le domaine `estora.kortex.sbs` vers le service `estora-api`, port 8000.
4. Si le paquet GHCR est privé, ajouter le registre `ghcr.io` dans Dokploy avec un jeton GitHub `read:packages`.
5. Redéployer : Dokploy tire la nouvelle image (`pull_policy: always`).

Le premier administrateur est créé au démarrage à partir de `ESTORA_ADMIN_EMAIL`
et `ESTORA_ADMIN_PASSWORD`. Aucun compte de démonstration n'existe en production.

## Sécurité

Regroupée dans `app/core/hardening.py` :

- **Clé JWT** : en production, l'API refuse de démarrer si `SECRET_KEY` est absente, par défaut ou de moins de 32 caractères.
- **Inscription** : un nouveau compte est toujours `acheteur` ; le rôle envoyé par le client est ignoré.
- **Authentification** : 10 connexions et 5 inscriptions par minute et par adresse IP, puis réponse 429.
- **Routes d'outillage** : `/docs`, `/redoc`, `/openapi.json`, `/debug`, `/metrics`, `/api/tests` et la liste des plugins répondent 404 en production.
- **En-têtes** : `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, et `Strict-Transport-Security` en production.
- **CORS** : aucune origine en production, sauf celles listées dans `ESTORA_CORS_ORIGINS`.
- **Justificatifs** : PDF, JPG ou PNG, 10 Mo maximum, signature du fichier contrôlée, nom de stockage généré, téléchargement réservé au propriétaire et à l'administration.

Limites connues : le compteur de tentatives est en mémoire (une seule instance) ;
Vault tourne en mode `dev` comme dans le socle, ce qui ne protège pas de secret
au repos ; les autres plugins du socle Kaapi n'ont pas été audités un par un.

## Migrations

Les migrations Alembic héritées d'un autre projet ont été supprimées. Le schéma
est créé par `python -m app.create_db` (idempotent). Pour une évolution de schéma
sur une base déjà en service, générer une migration :
`alembic revision --autogenerate -m "..."` puis `alembic upgrade head`.

## Dépannage du premier run

| Symptôme | Cause probable | Solution |
|----------|----------------|----------|
| `relation "estora_properties" does not exist` | Schéma non créé | `python -m app.create_db` |
| `relation "user" does not exist` | Tables d'auth absentes | Idem |
| Le conteneur `api` redémarre en boucle | Import de plugin / `.env` | `docker compose logs api` |
| `403` à la soumission d'un bien | Compte sans rôle collaborateur | Se connecter avec `collaborateur@estora.test` |
| Connexion mobile impossible | Mauvaise URL | Émulateur Android = `http://10.0.2.2:8003/api` |
