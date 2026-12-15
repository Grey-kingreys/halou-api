# Intégrer la PWA (parcours simple et mode Challenger)

Principe : **tout peut être entendu, rien n'est à lire ni à écrire, tout marche hors connexion.**
L'API ne renvoie que des codes stables (`femme`, `decrire_image`, `valide`) : la PWA les associe à une icône et
à un audio d'interface. Toutes les requêtes de l'application portent l'en-tête `X-Device-Token`.

Correspondance avec le cahier des charges : [cahier-des-charges.md](cahier-des-charges.md).

## 1. Première visite (MOB-06, SIM-01 à SIM-04)

| Étape | Côté PWA | Appel |
| --- | --- | --- |
| Langues | Trois gros boutons qui s'allument et disent leur nom | `GET /api/v1/languages` |
| Audios d'interface | Mis en cache par le service worker | `GET /api/v1/languages/{code}/pack` puis chaque `voiceGuides[clé]` |
| Consentement | Explication vocale, bouton vert (appui long : répéter) ou rouge | aucun : tout reste sur le téléphone |
| Identité anonyme | Tirer `id` (UUID v4) et `deviceSecret` (32 octets aléatoires en base64url), les garder dans IndexedDB | aucun |
| Profil (facultatif) | Âge et genre par pictogrammes, bouton « passer » | aucun |
| **Au retour du réseau** | Envoyer l'identité **avant** la file | `POST /api/v1/contributors` |

```json
POST /api/v1/contributors
{
  "id": "6f1c…",                       // UUID créé sur le téléphone
  "deviceSecret": "q3V…",              // secret créé sur le téléphone, ensuite dans X-Device-Token
  "languageCode": "fuf",
  "consent": {"accepted": true, "method": "bouton", "version": "2026-12", "givenAt": "2026-12-15T09:12:00Z"},
  "ageRange": "35_49",
  "gender": "femme"
}
→ 201 {"result": "accepte", "contributor": {…}}      renvoi : 200 {"result": "deja_recu", …}
```

`givenAt` est l'heure du « oui » sur le téléphone (le serveur la borne si l'horloge est fausse). Consentement
dit à voix haute (SIM-03) : `method: "vocal"` puis `POST /api/v1/me/consent-audio` (multipart `file`).
Aucun champ d'identité n'est accepté (422). Un identifiant déjà pris avec un autre secret : 409.

`missingVoiceGuides` liste les audios d'interface pas encore enregistrés : afficher l'icône seule en attendant.

## 2. Missions (MOB-01, SIM-05 à SIM-08, API-01 à API-04)

```json
POST /api/v1/missions/batch          {"size": 10}            // langue du profil par défaut
→ {"missions": [{"id": "…", "languageCode": "fuf", "kind": "decrire_image", "theme": "marche",
                 "imageUrl": "/media/missions/…png", "audioUrl": "/media/missions/fuf/…ogg",
                 "expiresAt": "2026-12-17T10:00:00Z"}],
   "reservedUntil": "2026-12-17T10:00:00Z"}
```

- Le lot est **réservé 48 h**. Redemander le lot renvoie d'abord les missions encore réservées : une réponse
  perdue ne fait rien perdre.
- Mettre en cache `imageUrl` et `audioUrl` (service worker), garder le lot dans IndexedDB.
- Une mission n'est jamais confiée deux fois à la même personne ; une mission pleine sort du circuit ; les
  missions, genres et régions les moins couverts passent d'abord.

## 3. Envoyer les voix (MOB-02 à MOB-05, API-06, API-07)

Enregistrer avec `MediaRecorder` (Opus/WebM sur Chrome Android, AAC/MP4 sur Safari iPhone), écarter sur place
ce qui est trop court, trop long ou trop faible (MOB-02), puis mettre en file avec un **UUID créé sur le
téléphone** :

```
POST /api/v1/recordings            (multipart/form-data)
X-Device-Token: <deviceSecret>
id=<uuid>  promptId=<id mission>  languageCode=fuf  durationMs=4200  recordedAt=2026-12-15T10:42:00Z
levelDbfs=-23.5  attempts=2  checksumSha256=<sha256 du fichier>  file=@voix.webm
```

| Réponse | Sens | Action du téléphone (MOB-04 : icône) |
| --- | --- | --- |
| `201` `result: accepte` | Reçu | « envoyé », retirer de la file |
| `200` `result: deja_recu` | Déjà reçu (renvoi après coupure) | « envoyé », retirer de la file |
| `422` `details.field = checksumSha256` | Fichier abîmé pendant l'envoi | Renvoyer |
| `422` autre | Format, durée, mission invalide | Retirer de la file, ne jamais renvoyer |
| `409` | Identifiant déjà pris par un autre téléphone | Nouvel UUID, renvoyer |
| `401` | Identité pas encore synchronisée ou révoquée | Envoyer d'abord `POST /contributors` |
| `429`, `5xx`, pas de réseau | Temporaire | Réessayer plus tard (attente croissante) |

Formats acceptés : WebM, OGG, M4A/AAC, MP3, WAV, 3GP, AMR, FLAC. Durée 0,8 s à 120 s, 10 Mo maximum.

**Après une longue coupure** : `POST /api/v1/sync/status {"recordingIds": […], "validationIds": […]}` dit ce que
le serveur a déjà ; ne renvoyer que le reste.

## 4. Écouter et juger (SIM-09, API-08)

1. `GET /api/v1/validation-tasks?limit=10` : voix de la même langue, jamais les siennes, avec `imageUrl` et
   `promptAudioUrl` de la mission pour juger en connaissance de cause.
2. Télécharger `audioUrl` **avec `X-Device-Token`** (les voix ne sont pas publiques).
3. Deux gros pouces ; pour un pouce en bas, une rangée d'icônes de raison (facultatif).
4. Envoyer par lots, chaque avis avec son propre UUID :

```json
POST /api/v1/validations
{"items": [{"id": "<uuid>", "recordingId": "<id>", "vote": "non", "reason": "bruit"}]}
→ {"items": [{"id": "<uuid>", "result": "accepte", "code": null}]}
```

Une voix est validée à 2 « oui » majoritaires (API-08). `accepte`, `deja_recu`, `refuse` : retirer de la file.

## 5. Mode Challenger (CHA-01 à CHA-07, API-09 à API-11)

```json
POST /api/v1/challenger/code     {"phone": "620 12 34 56"}          // ou {"email": "…"}
→ 202 {"challengeId": "…", "channel": "sms", "destination": "+22462•••••56", "expiresIn": 600,
       "devCode": "481203"}                                          // démo seulement (SMS simulé)

POST /api/v1/challenger/verify   {"challengeId": "…", "code": "481203"}
→ 200 {"result": "compte_cree" | "fusionne" | "deja_challenger", "contributor": {…, "mode": "challenger"},
       "merged": {"recordings": 3, "validations": 5, "points": 34}}
```

- Le compte s'ouvre **sur le téléphone déjà utilisé** : ses voix, votes et points restent (CHA-03).
- Même numéro sur un autre téléphone : `fusionne`. Ce téléphone agit désormais au nom du compte (même
  `X-Device-Token`), ses contributions sont rattachées au compte (API-10).
- Code faux : 422 `code_invalide` ; 5 essais, 10 minutes ; 5 codes par heure.

```json
GET /api/v1/me/rewards
→ {"mode": "challenger", "pointsConfirmed": 120, "pointsPending": 30, "streakDays": 4, "spokeToday": true,
   "nextStreakBonus": 8, "events": [{"kind": "enregistrement", "points": 10, "status": "en_attente", …}]}
```

| Règle | Points |
| --- | --- |
| Voix validée (CHA-05) | 10, confirmés à la validation (API-11) |
| Avis donné (CHA-05) | 2, confirmés seulement s'il va dans le sens de la décision finale |
| Série de jours (CHA-06) | 2e jour +2, 3e jour +4… plafonné à 10, suit le sort de la voix du jour |
| Voix rejetée ou retirée | Ses points sont annulés |

Hors connexion, afficher les points calculés localement comme « en attente » jusqu'à la réponse du serveur
(CHA-07).

## 6. Profil et retrait

- `PATCH /api/v1/me` : changer de langue ou de profil (pictogrammes).
- `DELETE /api/v1/me` : retrait du consentement. Voix supprimées du serveur, points annulés, numéro ou e-mail
  effacés, jeton révoqué. Confirmer à la voix avant l'appel, puis jouer `retrait_confirme`.

## Erreurs

Format commun ; `code` est stable, `message` est en français (pour les journaux et la personne qui aiderait) :

```json
{"error": {"code": "donnees_invalides", "message": "…", "details": {"field": "durationMs"}, "correlation_id": "…"}}
```
