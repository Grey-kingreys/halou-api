# Intégrer l'application mobile

Principe : **tout peut être entendu, rien n'est à lire ni à écrire, tout marche hors connexion.**
L'API ne renvoie que des codes stables (`femme`, `ecouter_repeter`) : l'application les associe à une icône et à
un guide vocal.

## 1. Premier lancement (une fois, de préférence en Wi-Fi)

| Étape | Appel | À garder sur le téléphone |
| --- | --- | --- |
| Écran « Choisissez votre langue » | `GET /api/v1/languages` | Langues (nom, nom natif, couleur) |
| Paquet de la langue choisie | `GET /api/v1/languages/{code}/pack` | `voiceGuides` (télécharger chaque fichier audio), `options`, `consentVersion` |
| Consentement | L'application joue `explication_consentement` puis `demande_consentement` | Réponse (« oui » dit ou bouton vert) |
| Inscription | `POST /api/v1/contributors` | **`deviceToken`**, donné une seule fois |
| Preuve du « oui » (si vocal) | `POST /api/v1/me/consent-audio` (multipart `file`) | - |

```json
POST /api/v1/contributors
{
  "languageCode": "fuf",
  "consent": {"accepted": true, "method": "vocal", "version": "2026-12"},
  "ageRange": "35_49",
  "gender": "femme",
  "region": "moyenne_guinee"
}
```

Âge, genre et région sont **facultatifs** : un écran par question, des icônes, un guide vocal
(`choisir_age`, puis `age_18_24`…), et un bouton « passer ». Aucun champ d'identité n'est accepté (422).

`missingVoiceGuides` liste les guides pas encore enregistrés : afficher l'icône seule en attendant.

## 2. Enregistrer (hors connexion)

1. `GET /api/v1/tasks?limit=20` dès qu'il y a du réseau : garder les consignes et télécharger leur `audioUrl` /
   `imageUrl`.
2. Pour chaque consigne : jouer l'audio → gros bouton micro → réécouter → « envoyer » ou « recommencer ».
3. Créer **l'identifiant sur le téléphone** (UUID v4) et mettre l'enregistrement en file locale.
4. Dès que le réseau revient, envoyer la file :

```
POST /api/v1/recordings            (multipart/form-data)
X-Device-Token: <jeton>
id=<uuid>  promptId=<id>  durationMs=4200  recordedAt=2026-12-15T10:42:00Z
checksumSha256=<sha256 du fichier>  file=@voix.m4a
```

| Réponse | Sens | Action du téléphone |
| --- | --- | --- |
| `201` `result: accepte` | Reçu | Supprimer de la file |
| `200` `result: deja_recu` | Déjà reçu (renvoi après coupure) | Supprimer de la file |
| `422` `details.field = checksumSha256` | Fichier abîmé pendant l'envoi | Renvoyer |
| `422` autre | Format, durée, consigne invalide | Retirer de la file (ne jamais renvoyer) |
| `409` | Identifiant déjà pris par un autre téléphone | Générer un nouvel UUID et renvoyer |
| `401` | Jeton révoqué | Repasser par l'inscription |
| `429`, `5xx`, pas de réseau | Temporaire | Réessayer plus tard (attente croissante) |

Formats acceptés : WAV, OGG, WebM, MP3, M4A/AAC, 3GP, AMR, FLAC. Durée 0,8 s à 120 s, 10 Mo maximum.
Conseil : 16 kHz mono suffit pour la parole et économise les données mobiles.

**Après une longue coupure**, avant de renvoyer toute la file :

```json
POST /api/v1/sync/status
{"recordingIds": ["…", "…"], "validationIds": ["…"]}
→ {"receivedRecordings": ["…"], "receivedValidations": []}
```

Supprimer de la file tout ce qui est déjà reçu, n'envoyer que le reste.

## 3. Écouter et juger les voix des autres

1. `GET /api/v1/validation-tasks?limit=10` → voix de la même langue, jamais les siennes. Règle de langue :
   on n'écoute et on ne juge que des voix de sa propre langue (celle du profil, qui suit un `PATCH /api/v1/me`).
   Ne pas envoyer `languageCode` : une autre langue que la sienne est refusée (422, `details.field` =
   `languageCode`).
2. Télécharger `audioUrl` **avec l'en-tête `X-Device-Token`** (les voix ne sont pas publiques).
3. Jouer `ecouter_et_juger` → deux gros boutons : ✅ / ❌ ; pour ❌, une rangée d'icônes de raison (facultatif).
4. Mettre l'avis en file avec son propre UUID, puis envoyer par lots :

```json
POST /api/v1/validations
{"items": [{"id": "<uuid>", "recordingId": "<id>", "vote": "non", "reason": "bruit"}]}
→ {"items": [{"id": "<uuid>", "result": "accepte", "code": null}]}
```

Chaque avis a son résultat : `accepte` et `deja_recu` → supprimer ; `refuse` → supprimer aussi (raison dans
`code` : `propre_enregistrement`, `autre_langue`, `enregistrement_introuvable`, `enregistrement_retire`).

## 4. Encourager, et respecter le droit de retrait

- `GET /api/v1/me/stats` → annoncer à voix haute : « Vous avez donné 12 phrases, 9 sont validées. Merci. »
- `PATCH /api/v1/me` → changer de langue ou de profil (icônes).
- `DELETE /api/v1/me` → retrait du consentement : voix supprimées du serveur, jeton révoqué. Demander une
  confirmation vocale avant l'appel, puis jouer `retrait_confirme` et effacer les données locales.

## Erreurs

Toutes les erreurs ont le même format ; `code` est stable, `message` est en français (pour les journaux, pas
pour l'utilisateur, qui entend un guide vocal) :

```json
{"error": {"code": "donnees_invalides", "message": "…", "details": {"field": "durationMs"}, "correlation_id": "…"}}
```
