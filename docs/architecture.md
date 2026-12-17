# Architecture

## Processus

| Processus | Image | Rôle |
| --- | --- | --- |
| **Nginx** | `nginx:1.27-alpine` | HTTPS, en-têtes de sécurité, service direct de `/media` (guides vocaux, consignes, images), taille des envois (12 Mo). |
| **API** | `docker/Dockerfile.api` | REST `/api/v1` sous Gunicorn + Uvicorn ; migrations au démarrage. |
| **PostgreSQL 16** | `postgres:16-alpine` | Données. |
| **SMTP** (Mailpit en développement) | `axllent/mailpit` | Envoi des codes de confirmation Challenger : `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`. Local : `localhost:4126`, boîte de réception sur `http://localhost:4125`. Compose racine : `mailpit:1025`. |
| **Redis 7** | `redis:7-alpine` | Quotas partagés entre les workers (inscriptions par IP, requêtes par téléphone). Sans Redis, repli en mémoire. |

Volumes : `pgdata` (base), `media` (fichiers publics), `recordings` (voix, **privées**), `redisdata`.

## Couches

```mermaid
flowchart LR
    App[Application mobile<br/>hors connexion] -->|X-Device-Token| Nginx
    BO[Back-office] -->|JWT| Nginx
    Nginx -->|/media| Media[(media public)]
    Nginx --> Routes
    subgraph API FastAPI
        Routes["Routes<br/>api/v1/app · api/v1/admin"] --> Services["Services<br/>règles métier, audit"]
        Services --> Repos["Repositories<br/>SQL uniquement"]
        Services --> Storage["core/storage<br/>reconnaissance des formats"]
    end
    Repos --> PG[(PostgreSQL)]
    Storage --> Voix[(storage/recordings<br/>privé)]
    Routes -. quotas .-> Redis[(Redis)]
```

Règles reprises de `guinee-ia-back` : routes minces, une seule logique métier par service, repositories sans
règle, contrat Pydantic en camelCase, erreurs `{error: {code, message, details, correlation_id}}`, toute écriture
du back-office tracée dans `audit_logs`.

## Deux publics, deux authentifications

| | Application | Back-office |
| --- | --- | --- |
| Préfixe | `/api/v1/…` | `/api/v1/admin/…` |
| Identité | Téléphone pseudonyme, jeton d'appareil `X-Device-Token` (empreinte SHA-256 en base, révocable) | Compte nominatif, JWT (accès 15 min, rafraîchissement 7 jours), verrouillage après 5 échecs |
| Création | `POST /contributors` : langue + consentement, 10 par heure et par IP | `scripts/init_db.py`, puis `POST /admin/users` |

## Modèle de données

```mermaid
erDiagram
    languages ||--o{ voice_guides : "dit à voix haute"
    languages ||--o{ prompts : ""
    languages ||--o{ contributors : "langue choisie"
    contributors ||--o{ recordings : "prête sa voix"
    prompts ||--o{ recordings : "consigne"
    recordings ||--o{ validations : "écoutes"
    contributors ||--o{ validations : "auditeur"
    users ||--o{ recordings : "contrôle linguistique"
    accounts ||--o{ contributors : "téléphones du compte Challenger"
    contributors ||--o{ point_entries : "points"
    recordings ||--o{ point_entries : "crédités à la validation"
```

| Table | Points clés |
| --- | --- |
| `languages` | Code ISO 639-3 (`fuf` Pular, `sus` Soussou, `emk` Malinké), couleur du bouton, activation. |
| `voice_guides` | Les 4 audios dits dans la langue aux personnes non connectées : `choisir_langue`, `consentement`, `aucune_mission`, `consigne_mission`. Clés : `VOICE_GUIDE_KEYS` ; les lignes d'anciennes clés sont ignorées. |
| `prompts` | Consigne : `ecouter_repeter`, `decrire_image`, `repondre_question`, `parole_libre`. Publiable seulement avec son contenu : image, mot et phrase pour `decrire_image`, au moins un texte (langue ou français) pour les autres. Audio facultatif : sans lui, la consigne dite est le guide `consigne_mission` de la langue. |
| `contributors` | Aucune identité. Langue, tranche d'âge, genre, région, variante (facultatifs), consentement (méthode, version, date, audio du « oui »). |
| `recordings` | Identifiant créé par le téléphone (idempotence). Profil du locuteur figé à l'enregistrement. Fichier, format, durée, SHA-256, votes, transcription, contrôle. |
| `validations` | Un avis par auditeur et par voix (contrainte unique). Identifiant créé par le téléphone. |
| `accounts` | Compte Challenger : numéro (format international) et/ou email, chacun unique. Plusieurs téléphones (`contributors.account_id`) peuvent le partager. |
| `verification_codes` | Code de confirmation à 6 chiffres : empreinte HMAC seulement, expiration, nombre d'essais, usage unique. |
| `point_entries` | Points crédités à la validation d'une voix : une ligne par voix, personne et origine (`enregistrement` 10, `ecoute` 2). |

## Règles métier importantes

- **Idempotence** : `POST /recordings` et `POST /validations` acceptent le renvoi d'un même identifiant sans
  doublon (`deja_recu`). Un identifiant utilisé par un autre téléphone → 409.
- **Formats** reconnus aux premiers octets (WAV, OGG, WebM, MP3, M4A, 3GP, AMR, FLAC) : un fichier qui n'est pas
  un son est refusé, quel que soit son nom. Durée 0,8 s à 120 s, 10 Mo maximum.
- **Intégrité** : si le téléphone envoie `checksumSha256` et qu'il ne correspond pas, le fichier est supprimé et
  l'envoi refusé (422) : le téléphone le renvoie.
- **Consensus** : `VALIDATION_VOTES_REQUIRED` (3) « oui » majoritaires, de 3 personnes différentes → `valide`, et la voix entre
  alors dans le jeu de données (tableau de bord et export CSV, qui filtrent sur ce statut) ; autant de « non »
  majoritaires → `rejete`. La décision d'un linguiste l'emporte et fige le statut.
- **Mode Challenger** : un téléphone confirme un code reçu par email (SMTP, Mailpit en développement) ou par SMS
  simulé (journalisé, renvoyé dans la réponse seulement avec `ENVIRONMENT=development`) et rejoint un compte. Un
  numéro ou une email n'appartient qu'à un compte ; un second téléphone qui confirme le même contact rejoint ce
  compte sans rien perdre. Détail et codes d'erreur : `docs/integration-application.md`, section 5.
- **Points** : crédités seulement quand une voix devient `valide` (10 à l'auteur, 2 à chaque auditeur), jamais deux
  fois. « En attente » tant que le téléphone n'a pas de compte, « confirmés » ensuite. Série de jours et bonus
  calculés à la lecture (`GET /me/points`).
- **Distribution des consignes** : jamais deux fois la même à une personne, les moins fournies d'abord, celles
  qui ont atteint leur objectif en dernier.
- **Retrait** (`DELETE /me`) : fichiers supprimés du disque, enregistrements marqués `retire` (jamais exportés),
  profil effacé, jeton révoqué.

## Rôles

| Rôle | Langues, consignes | Écouter les voix | Contrôler / transcrire | Contributeurs | Export | Comptes, journal |
| --- | --- | --- | --- | --- | --- | --- |
| Super-administrateur | Oui | Oui | Oui | Oui | Oui | Oui |
| Linguiste | Oui | Oui | Oui | Non | Non | Non |
| Analyste | Lecture | Oui | Non | Oui | Oui | Non |

Les permissions se règlent dans `/admin/roles` (rôles personnalisés possibles).
