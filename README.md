# KUMA API : La voix de nos langues

API de collecte de voix en **Pular, Soussou et Malinké**, conçue pour des personnes qui ne savent ni lire ni
écrire, sur des téléphones simples et un réseau intermittent.

- **Application (sans compte)** : paquet vocal hors connexion, inscription par icônes, consentement vocal,
  consignes à écouter, envoi des voix, écoutes de validation « oui / non », synchronisation, droit de retrait.
- **Back-office** : langues et guides vocaux, consignes (audio + image), contrôle et transcription des voix,
  tableau de bord (heures par langue, équilibre âge / genre / région), export du jeu de données, comptes, rôles, journal.

Stack : FastAPI · SQLAlchemy 2 async · PostgreSQL 16 · Redis 7 · Alembic · Docker · Nginx. Même architecture que
`guinee-ia-back` : routes minces → services (règles métier) → repositories (SQL).

## Démarrer

```powershell
copy .env.example .env
docker compose -f compose.dev.yml up -d          # PostgreSQL + Redis
uv sync
uv run python scripts/init_db.py                  # migrations, rôles, 3 langues, super-admin
uv run python scripts/seed_demo.py                # 5 consignes publiées par langue (audio = bip de démo)
uv run uvicorn app.main:app --reload
```

- Swagger : http://localhost:8000/docs
- Compte de développement : `admin@kuma.gn` / `ChangeMoi!2026`

Tout en conteneurs, API comprise : `docker compose -f compose.dev.yml --profile api up -d --build`.

## Tests et qualité

```powershell
uv run pytest                                     # SQLite, aucun service requis
$env:TEST_DATABASE_URL="postgresql+asyncpg://kuma:kuma@localhost:5432/kuma_test"; uv run pytest
uv run ruff check . ; uv run ruff format --check .
```

## Production

`compose.yml` lance l'API (Gunicorn + Uvicorn, migrations au démarrage), PostgreSQL, Redis et Nginx.
Renseigner `.env` (`SECRET_KEY`, `POSTGRES_PASSWORD`, `ENVIRONMENT=production`, `ADMIN_PASSWORD`) et le domaine
dans `infrastructure/nginx/kuma.conf`, puis :

```bash
docker compose up -d --build
docker compose exec api python scripts/init_db.py
```

Sauvegarder **ensemble** la base et le volume `recordings` (les voix).

## Documentation

| Document | Contenu |
| --- | --- |
| [docs/architecture.md](docs/architecture.md) | Couches, modèle de données, sécurité, Redis |
| [docs/integration-application.md](docs/integration-application.md) | Parcours de l'application et protocole hors connexion (pour le front) |
| [docs/donnees-collectees.md](docs/donnees-collectees.md) | Quelles données on collecte, pourquoi, et ce qu'on ne collecte pas |

## Structure

```
app/
  api/v1/app/        routes de l'application (X-Device-Token)
  api/v1/admin/      routes du back-office (JWT)
  core/              config, erreurs, sécurité, quotas, stockage des fichiers
  database/          modèles, repositories, session
  schemas/           contrat d'API (Pydantic, camelCase)
  services/          règles métier
migrations/          Alembic
scripts/             init_db.py, seed_demo.py
tests/               unit/, integration/
```
