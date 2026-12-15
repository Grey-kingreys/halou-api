# Koumakaan API : La voix de nos langues

API de collecte de voix en **Pular, Soussou et Malinké**, conçue pour des personnes qui ne savent ni lire ni
écrire, sur des téléphones simples et un réseau intermittent.

- **Application (sans compte)** : paquet vocal hors connexion, inscription par icônes, consentement vocal,
  consignes à écouter, envoi des voix, écoutes de validation « oui / non », synchronisation, droit de retrait.
- **Mode Challenger** : compte facultatif (téléphone ou email) avec code de confirmation, points et série de jours.
- **Back-office** : langues et guides vocaux, consignes (audio + image, mot et phrase en français), contrôle et transcription des voix,
  tableau de bord (heures par langue, équilibre âge / genre / région), export du jeu de données, comptes, rôles, journal.

Stack : FastAPI · SQLAlchemy 2 async · PostgreSQL 16 · Redis 7 · Alembic · Docker · Nginx. Même architecture que
`guinee-ia-back` : routes minces → services (règles métier) → repositories (SQL).

## Démarrer

Ports Kumakaan (plage 41xx) : API 4100, PostgreSQL 4132, Redis 4179 ; web sur 4101, PWA sur 4102.

```powershell
copy .env.example .env                            # puis renseigner ADMIN_PASSWORD et DEMO_ADMIN_PASSWORD (valeurs factices)
docker compose -f compose.dev.yml up -d postgres redis
uv sync
uv run alembic upgrade head                       # migrations
uv run python scripts/init_db.py                  # migrations, rôles, 3 langues, super-admin
uv run python scripts/seed_demo.py                # données de démo, relançable sans doublon
uv run uvicorn app.main:app --reload --port 4100
```

- Swagger : http://localhost:4100/docs
- Compte de développement : `admin@kumakaan.gn` / `ChangeMoi!2026` (ou `ADMIN_EMAIL` / `ADMIN_PASSWORD` du `.env`)
- Données de démo (`scripts/seed_demo.py`) : par langue, 3 consignes « décrire une image » publiées (photos de
  `scripts/demo_images/`, crédits dans `scripts/demo_images/CREDITS.md`) et une consigne texte ; compte de démo créé si `DEMO_ADMIN_EMAIL` et `DEMO_ADMIN_PASSWORD`
  sont renseignés dans `.env`.
- Audio du nom de la langue : chaque langue porte l'audio de son nom, dit dans la langue (`nameAudioUrl`), obligatoire
  pour l'ouvrir. Une nouvelle langue naît en brouillon ; `PUT /admin/languages/{code}/name-audio` (multipart `file`) envoie
  ou remplace l'audio, puis `PATCH /admin/languages/{code}` avec `isActive: true` l'ouvre (sans audio : 422,
  `details.missing = ["nameAudio"]`). `DELETE .../name-audio` le retire, langue fermée seulement. `GET /languages` ne
  liste que les langues ouvertes avec audio. `scripts/init_db.py` rattache les 3 enregistrements de l'équipe
  (`scripts/demo_audio/`, copiés de la PWA) aux langues `fuf`, `sus` et `emk`, sans écraser un audio déjà présent.
- Mode Challenger : `POST /me/challenger/code` envoie un code à 6 chiffres (email par SMTP, SMS simulé),
  `POST /me/challenger/confirm` le vérifie et passe le téléphone en Challenger ; un numéro ou une email n'appartient
  qu'à un compte, un second téléphone qui confirme le même contact rejoint ce compte (voix et points
  gardés). `GET /me/points` donne points confirmés ou en attente, série de jours et bonus. Détail :
  `docs/integration-application.md` section 5.
- Email : `SMTP_HOST` (vide = envoi désactivé), `SMTP_PORT`, `SMTP_FROM`, et `SMTP_USERNAME`, `SMTP_PASSWORD`,
  `SMTP_STARTTLS` facultatifs. En développement, Mailpit : SMTP `localhost:4126`, interface http://localhost:4125.
- Mot et phrase : chaque consigne image porte `wordFr` et `sentenceFr` (ex. « chaise », « Une chaise en bois. »),
  exigés pour la publier ; chaque voix envoyée doit indiquer son `promptId` et reçoit ainsi son mot et sa phrase dans
  l'export CSV (colonnes dans `docs/donnees-collectees.md`). Le seed les renseigne et met à jour les consignes de démo
  déjà en base.
- Validation : une voix est validée quand 3 personnes différentes l'ont jugée correcte (`VALIDATION_VOTES_REQUIRED`,
  3 par défaut) ; elle entre alors dans le jeu de données (tableau de bord et export CSV).
- Quota d'une consigne : l'objectif `targetRecordings` se compte en voix validées (`validatedCount`), pas en voix reçues ; une voix rejetée par un linguiste sort du compte.
- Points de vote : seuls les auditeurs qui ont voté « oui » reçoivent les 2 points d'une voix validée, un « non » ne rapporte rien ; l'auteur garde ses 10 points.
- Tableau de bord : `GET /admin/dashboard` donne en plus `breakdowns` (régions, genres, tranches d'âge, parcours simple ou Challenger) avec voix, heures collectées et heures validées par ligne.
- CORS : origines autorisées dans `CORS_ORIGINS` (web 4101 et PWA 4102 par défaut).
- Contrat : `uv run python scripts/export_openapi.py` régénère `openapi.json`, source des types du web et de la PWA.

Tout en conteneurs, API comprise : `docker compose -f compose.dev.yml --profile api up -d --build`.

## Tests et qualité

```powershell
uv run pytest                                     # SQLite, aucun service requis
$env:TEST_DATABASE_URL="postgresql+asyncpg://kumakaan:kumakaan@localhost:4132/kumakaan_test"; uv run pytest
uv run ruff check . ; uv run ruff format --check .
```

## Production

`compose.yml` lance l'API (Gunicorn + Uvicorn, migrations au démarrage), PostgreSQL, Redis et Nginx.
Renseigner `.env` (`SECRET_KEY`, `POSTGRES_PASSWORD`, `ENVIRONMENT=production`, `ADMIN_PASSWORD`) et le domaine
dans `infrastructure/nginx/kumakaan.conf`, puis :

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
scripts/             init_db.py, seed_demo.py, export_openapi.py
tests/               unit/, integration/
```
