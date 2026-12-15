# Kumakaan API

API NestJS de Kumakaan, l'application de collecte vocale en pular, soussou et malinké. Elle sert deux clients :

- l'app mobile Flutter des contributeurs (hors connexion d'abord) ;
- la plateforme web Next.js des administrateurs et collaborateurs.

Fonctionnalités et identifiants (MOB-xx, WEB-xx, API-xx) : `../docs/fonctionnalites.md`.

Stack : NestJS 11, Prisma 7 (driver adapter `@prisma/adapter-pg`) et PostgreSQL 16, JWT (`@nestjs/jwt`, guard maison), `class-validator`, Swagger (`@nestjs/swagger`), upload multipart (multer via `@nestjs/platform-express`), mots de passe hachés avec `bcryptjs`.

## Démarrage

Prérequis : Node.js 22 ou plus, pnpm 10, Docker.

```bash
pnpm install                 # installe et génère le client Prisma (postinstall)
cp .env.example .env         # valeurs de dev factices, à adapter
docker compose up -d         # PostgreSQL 16 sur localhost:5432
pnpm db:migrate              # applique les migrations (prisma migrate dev)
pnpm db:seed                 # compte ADMIN (ADMIN_EMAIL, ADMIN_PASSWORD) et missions d'exemple
pnpm start:dev               # API sur http://localhost:3000/api/v1
```

- Documentation interactive : http://localhost:3000/docs
- Document OpenAPI brut : http://localhost:3000/docs-json
- Santé : `GET http://localhost:3000/api/v1/health`

L'API refuse de démarrer si une variable d'environnement manque ou est invalide : le message liste les variables en cause (`src/config/env.validation.ts`).

## Variables d'environnement

Toutes sont décrites dans `.env.example`. `.env` n'est jamais versionné.

| Variable | Rôle |
|---|---|
| `NODE_ENV` | `development`, `test` ou `production` |
| `PORT` | port HTTP (3000 par défaut) |
| `DATABASE_URL` | connexion PostgreSQL |
| `CORS_ORIGIN` | origines autorisées pour la plateforme web, séparées par des virgules |
| `JWT_SECRET` | secret de signature des JWT, 32 caractères minimum |
| `JWT_EXPIRES_IN` | durée des jetons des comptes web (ex. `8h`) |
| `CONTRIBUTOR_JWT_EXPIRES_IN` | durée des jetons contributeurs (ex. `365d`, l'app travaille hors connexion) |
| `STORAGE_DIR` | dossier local des fichiers audio et images (ignoré par git) |
| `STORAGE_PUBLIC_URL` | URL de base renvoyée par `StorageService.url()` |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | premier compte ADMIN, lus uniquement par le seed |

## Arborescence

```
prisma/
  schema.prisma          modèle de données (tables de la section 4 des fonctionnalités)
  migrations/            migrations SQL versionnées
  seed.ts                compte ADMIN et missions d'exemple
prisma.config.ts         configuration Prisma 7 (schéma, migrations, seed, URL)
scripts/
  export-openapi.ts      génère openapi.json sans base ni port ouvert
openapi.json             contrat versionné, consommé par le web et le mobile
src/
  main.ts                démarrage : préfixe, CORS, Swagger, écoute
  app.setup.ts           réglages partagés par main.ts et l'export OpenAPI
  app.module.ts          assemblage des modules et des guards globaux
  config/                validation de l'environnement et accès typé (AppConfigService)
  prisma/                PrismaModule global et PrismaService (connexion, fermeture)
  storage/               interface StorageService et implémentation disque local
  common/                filtre d'erreurs, guards JWT et rôles, décorateurs, types partagés
  generated/prisma/      client Prisma généré (ignoré par git)
  health/                GET /health
  auth/                  connexion des comptes web
  contributors/          inscription des contributeurs et profil
  prompts/               missions (administration)
  assignments/           lots de missions réservés
  recordings/            réception des enregistrements
  validations/           écoute et vote
  rewards/               points
  stats/                 statistiques (administration)
  export/                export Hugging Face (administration)
```

Chaque module de domaine contient `*.module.ts`, `*.controller.ts`, `*.service.ts` et `dto/`.

| Module | Routes | Rôle requis | État |
|---|---|---|---|
| health | `GET /health` | public | fait |
| auth | `POST /auth/login`, `GET /auth/me` | public, ADMIN ou COLLABORATOR | fait |
| contributors | `POST /contributors`, `GET /contributors/me`, `PATCH /contributors/me` | public, CONTRIBUTOR | fait |
| prompts | `GET/POST /prompts`, `GET/PATCH/DELETE /prompts/:id`, `POST /prompts/import/sentences`, `POST /prompts/import/images` | ADMIN | CRUD fait, imports `TODO(API-05)` |
| assignments | `POST /assignments/batch` | CONTRIBUTOR | `TODO(API-01..04)` |
| recordings | `PUT /recordings/:id`, `GET /recordings/mine` | CONTRIBUTOR | idempotence faite, contrôles `TODO(API-06)` |
| validations | `GET /validations/queue`, `POST /validations` | CONTRIBUTOR | file et vote faits, règle des 2 votes `TODO(API-08)` |
| rewards | `GET /rewards/me` | CONTRIBUTOR | lecture faite, crédit `TODO(API-09)` |
| stats | `GET /stats` | ADMIN | `TODO(API-12)` |
| export | `GET /export/huggingface` | ADMIN | `TODO(API-12)` |

Les tables `redemption`, `campaign` et `moderation_flag` (bonus et maquettes) existent dans le schéma, sans module.

## Conventions

**Préfixe et versions.** Toutes les routes sont sous `/api/v1`. Swagger reste hors préfixe (`/docs`, `/docs-json`).

**Validation.** `ValidationPipe` global avec `whitelist`, `forbidNonWhitelisted` et `transform` : un champ inconnu renvoie 400, les types sont convertis d'après les DTO.

**Erreurs.** Toute erreur sort au même format, produit par `AllExceptionsFilter` :

```json
{
  "statusCode": 409,
  "error": "Conflict",
  "message": "Recording 3f2c... already exists for another contributor",
  "path": "/api/v1/recordings/3f2c...",
  "timestamp": "2026-12-15T10:00:00.000Z"
}
```

`message` est une liste pour les erreurs de validation. Les erreurs Prisma connues sont traduites (P2002 et P2003 en 409, P2025 en 404) ; toute autre erreur devient un 500 sans détail, journalisé côté serveur. Une route pas encore écrite répond 501 `Not implemented yet: <ID>`.

**Authentification.** Toutes les routes exigent `Authorization: Bearer <jwt>`, sauf celles marquées `@Public()`. Deux familles de jetons, même secret :

- comptes web : `POST /auth/login` (email et mot de passe), rôle `ADMIN` ou `COLLABORATOR` ;
- contributeurs : `POST /contributors` avec l'UUID généré par le téléphone, rôle `CONTRIBUTOR`. L'appel est idempotent : rejoué, il renvoie le profil existant inchangé et un nouveau jeton.

Chaque route déclare ses rôles avec `@Roles(...)` (`RolesGuard`), et `@CurrentUser()` donne le contenu du jeton (`sub`, `role`).

**Idempotence.** Les objets créés sur le téléphone (contributeur, enregistrement, vote) ont pour clé primaire l'UUID fourni par le client. Un envoi rejoué renvoie l'objet déjà stocké ; le même UUID utilisé par un autre contributeur renvoie 409.

**Stockage.** Les services injectent `StorageService` par le jeton `STORAGE_SERVICE`. L'implémentation actuelle écrit sur disque (`STORAGE_DIR`) ; passer à S3 revient à changer le `useClass` de `StorageModule`.

**TODO.** Une règle métier non écrite porte un commentaire `// TODO(<ID>): <règle>` avec l'identifiant de `docs/fonctionnalites.md`.

**Contrat OpenAPI.** Après tout changement de route ou de DTO, lancer `pnpm openapi:export` et versionner `openapi.json`.

## Commandes

| Commande | Effet |
|---|---|
| `pnpm start:dev` | API en mode watch |
| `pnpm build` puis `pnpm start:prod` | build et lancement de production |
| `pnpm test` | tests unitaires (jest, sans base) |
| `pnpm test:e2e` | test e2e (demande `.env` et la base démarrée) |
| `pnpm db:migrate` | crée et applique une migration (`prisma migrate dev`) |
| `pnpm db:deploy` | applique les migrations en production (`prisma migrate deploy`) |
| `pnpm db:seed` | seed idempotent |
| `pnpm prisma:generate` | régénère le client Prisma dans `src/generated/prisma` |
| `pnpm openapi:export` | régénère `openapi.json` sans base de données |
| `pnpm exec eslint "{src,apps,libs,test}/**/*.ts"` | lint sans correction (`pnpm lint` corrige les fichiers) |
