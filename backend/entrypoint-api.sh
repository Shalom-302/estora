#!/bin/bash
set -e

cd backend

# Apply database migrations (idempotent: no-op if already up to date).
# Migrations are authored explicitly with `shaapi db generate`, never
# auto-generated at boot.
alembic upgrade head

# Development only: demo accounts and properties on an empty database.
# Never runs outside dev (the command itself refuses). SEED_DEMO=false to opt out.
if [ "${ENVIRONMENT:-dev}" = "dev" ] && [ "${SEED_DEMO:-true}" = "true" ]; then
  (cd .. && python -m backend.cli seed-demo --if-empty) || echo "demo seed skipped (error above)"
fi

# Vitrine du POC (tout environnement) : SEED_SHOWCASE=true crée deux comptes
# fictifs et douze biens à vérifier, SEED_SHOWCASE=purge les retire.
if [ "${SEED_SHOWCASE:-false}" = "true" ]; then
  (cd .. && python -m backend.cli seed-showcase) || echo "showcase seed skipped (error above)"
elif [ "${SEED_SHOWCASE:-false}" = "purge" ]; then
  (cd .. && python -m backend.cli purge-showcase) || echo "showcase purge skipped (error above)"
fi

# Live-reload in development (the source is bind-mounted by the dev compose).
# In production (ENVIRONMENT=prod) the baked-in code is served without reload.
RELOAD=""
if [ "${ENVIRONMENT:-dev}" = "dev" ]; then
  RELOAD="--reload"
fi

# Start the API server (exec => uvicorn becomes PID 1 and receives signals)
exec uvicorn backend.main:app --host 0.0.0.0 --port 8000 $RELOAD
