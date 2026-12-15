# Architecture

## Processus

| Processus | Image | Rôle |
| --- | --- | --- |
| **Nginx** | `nginx:1.27-alpine` | HTTPS, en-têtes de sécurité, service direct de `/media` (guides vocaux, consignes, images), taille des envois (12 Mo). |
| **API** | `docker/Dockerfile.api` | REST `/api/v1` sous Gunicorn + Uvicorn ; migrations au démarrage. |
| **PostgreSQL 16** | `postgres:16-alpine` | Données. |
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
```

| Table | Points clés |
| --- | --- |
| `languages` | Code ISO 639-3 (`fuf` Pular, `sus` Soussou, `emk` Malinké), couleur du bouton, activation. |
| `voice_guides` | Phrase de l'interface dite dans la langue (`bienvenue`, `appuyer_pour_parler`…). Clés : `VOICE_GUIDE_KEYS`. |
| `prompts` | Mission commune aux langues : type (`ecouter_repeter`, `decrire_image`, `repondre_question`, `parole_libre`), thème, image, quota par langue. Publiable si elle a au moins une consigne audio (et son image pour `decrire_image`). |
| `prompt_audios` | Consigne de la mission dans une langue, et son compteur de voix. |
| `assignments` | Mission réservée à un contributeur dans une langue pendant 48 h (unique : jamais deux fois). |
| `contributors` | Aucune identité. Langue, tranche d'âge, genre, région, variante (facultatifs), consentement (méthode, version, date, audio du « oui »). |
| `recordings` | Identifiant créé par le téléphone (idempotence). Profil du locuteur figé à l'enregistrement. Fichier, format, durée, SHA-256, votes, transcription, contrôle. |
| `validations` | Un avis par auditeur et par voix (contrainte unique). Identifiant créé par le téléphone. |
| `reward_events` | Points (voix, avis, série), en attente puis confirmés ou annulés quand la voix est jugée. |
| `verification_codes` | Codes du mode Challenger : empreinte HMAC, expiration, essais. |

## Règles métier importantes

- **Idempotence** : `POST /recordings` et `POST /validations` acceptent le renvoi d'un même identifiant sans
  doublon (`deja_recu`). Un identifiant utilisé par un autre téléphone → 409.
- **Formats** reconnus aux premiers octets (WAV, OGG, WebM, MP3, M4A, 3GP, AMR, FLAC) : un fichier qui n'est pas
  un son est refusé, quel que soit son nom. Durée 0,8 s à 120 s, 10 Mo maximum.
- **Intégrité** : si le téléphone envoie `checksumSha256` et qu'il ne correspond pas, le fichier est supprimé et
  l'envoi refusé (422) : le téléphone le renvoie.
- **Consensus** : `VALIDATION_VOTES_REQUIRED` (2) « oui » majoritaires → `valide` ; autant de « non »
  majoritaires → `rejete`. La décision d'un linguiste l'emporte et fige le statut.
- **Distribution des missions** : lots de 10 réservés 48 h ; une mission pleine (voix reçues + réservations en
  cours) sort du circuit ; jamais deux fois la même ; les missions les moins couvertes d'abord, puis celles où
  le genre et la région du contributeur manquent.
- **Identité anonyme** : UUID et secret tirés par le téléphone hors connexion ; seule l'empreinte du secret est
  gardée. Un téléphone rattaché à un compte Challenger agit au nom du compte (`merged_into_id`).
- **Points** : jamais crédités avant que la voix soit jugée ; un avis ne rapporte que s'il va dans le sens de
  la décision finale.
- **Retrait** (`DELETE /me`) : fichiers supprimés du disque, enregistrements marqués `retire` (jamais exportés),
  profil effacé, jeton révoqué.

## Rôles

| Rôle | Langues, consignes | Écouter les voix | Contrôler / transcrire | Contributeurs | Export | Comptes, journal |
| --- | --- | --- | --- | --- | --- | --- |
| Administrateur | Oui | Oui | Oui | Oui | Oui | Oui |
| Linguiste | Oui | Oui | Oui | Non | Non | Non |
| Collaborateur | Lecture | Oui | Non | Oui | Oui | Non |

Les permissions se règlent dans `/admin/roles` (rôles personnalisés possibles).
