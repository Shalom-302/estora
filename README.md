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

## Avant la production

- Remplacer le `SECRET_KEY` de `.env` et passer `ENVIRONMENT=production`
  (désactive les comptes de démonstration).
- Restreindre `CORS_ORIGINS` et changer les identifiants PostgreSQL, MinIO et Vault.
- Déplacer les justificatifs vers un stockage objet privé (plugin `file_storage` / MinIO).

---

## Dépannage du premier run

| Symptôme | Cause probable | Solution |
|----------|----------------|----------|
| `relation "estora_properties" does not exist` | Schéma non créé | `python -m app.create_db` |
| `relation "user" does not exist` | Tables d'auth absentes | Idem |
| Le conteneur `api` redémarre en boucle | Import de plugin / `.env` | `docker compose logs api` |
| `403` à la soumission d'un bien | Compte sans rôle collaborateur | Se connecter avec `collaborateur@estora.test` |
| Connexion mobile impossible | Mauvaise URL | Émulateur Android = `http://10.0.2.2:8003/api` |
