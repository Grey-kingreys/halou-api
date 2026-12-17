# Intégrer l'application mobile

Principe : **tout peut être entendu, rien n'est à lire ni à écrire, tout marche hors connexion.**
L'API ne renvoie que des codes stables (`femme`, `ecouter_repeter`) : l'application les associe à une icône et à
un guide vocal.

## 1. Premier lancement (une fois, de préférence en Wi-Fi)

| Étape | Appel | À garder sur le téléphone |
| --- | --- | --- |
| Écran « Choisissez votre langue » | `GET /api/v1/languages` | Langues : `code`, `name`, `nativeName`, `color` et `nameAudioUrl` (le nom de la langue, dit dans la langue : à jouer sur chaque bouton, à télécharger). Seules les langues ouvertes qui ont cet audio sont listées |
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

Âge, genre et région sont **facultatifs** à l'inscription simple : un écran par question, des icônes, et un bouton « passer ».
Un compte Challenger les complète une fois, avec le nom (`PUT /me/profile`). Aucun champ d'identité n'est accepté (422).

Le nom de chaque langue est dit par un audio obligatoire (`nameAudioUrl`, aussi dans `language` du paquet) : une langue sans cet audio n'apparaît pas.
`missingVoiceGuides` liste les guides pas encore enregistrés : afficher l'icône seule en attendant.

## 2. Enregistrer (hors connexion)

1. `GET /api/v1/tasks?limit=20` dès qu'il y a du réseau : garder les consignes et télécharger leur `audioUrl` /
   `imageUrl`. Derrière chaque image se cache un mot et une phrase en français (`wordFr`, ex. « chaise », et
   `sentenceFr`, ex. « Une chaise en bois. »), `null` pour les autres consignes. Ils servent d'étiquettes au jeu de
   données : l'application peut les garder, la voix y est liée par `promptId`. L'objectif d'une consigne se compte en
   voix **validées** (`validatedCount` côté back-office), pas en voix reçues : une consigne dont l'objectif est
   atteint passe en dernier dans la liste.
2. Pour chaque consigne : jouer un seul son, l'audio ou, s'il est `null`, le guide vocal `consigne_mission` de la langue
   (sans image ni audio, afficher `textNative` ou `textFr`) → gros bouton micro → réécouter → « envoyer » ou « recommencer ».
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
| `422` `details.field = promptId` | Consigne absente, invalide ou inconnue | Retirer de la file (ne jamais renvoyer) |
| `422` autre | Format ou durée invalide | Retirer de la file (ne jamais renvoyer) |
| `409` | Identifiant déjà pris par un autre téléphone | Générer un nouvel UUID et renvoyer |
| `401` | Jeton révoqué | Repasser par l'inscription |
| `429`, `5xx`, pas de réseau | Temporaire | Réessayer plus tard (attente croissante) |

`promptId` est **obligatoire** : chaque voix appartient à une consigne, c'est ce qui la relie à son mot et sa phrase.
La langue de la voix est celle de la consigne (`languageCode` n'est plus lu).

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

## 5. Mode Challenger (compte, points, série de jours)

Le bouton « Challenger » propose de créer un compte avec un numéro de téléphone (par défaut) ou une adresse email.
Le téléphone reste le même : le jeton `X-Device-Token` ne change pas, ses voix et ses avis sont gardés.

```json
POST /api/v1/me/challenger/code          (X-Device-Token)
{"phone": "620 00 00 00"}                 ou   {"email": "amadou@kumakaan.gn"}
→ 202 {"channel": "sms", "targetMasked": "+224*******00", "expiresInSeconds": 600, "devCode": null}

POST /api/v1/me/challenger/confirm
{"phone": "620 00 00 00", "code": "123456"}   (la même cible que la demande)
→ 200 {"contributor": {"mode": "challenger", "phoneMasked": "+224*******00", …}, "joinedExistingAccount": false}
```

- Un numéro sans « + » reçoit l'indicatif de la Guinée (+224). Un seul des deux champs, jamais les deux.
- **Par email**, le message part vraiment (en développement : Mailpit, `http://localhost:4125`).
- **Par SMS**, l'envoi est simulé : le code est écrit dans le journal du serveur et, **uniquement avec
  `ENVIRONMENT=development`**, renvoyé dans `devCode` pour tester. Jamais en production, où le SMS est refusé (502)
  tant qu'aucun fournisseur n'est branché.
- Le code : 6 chiffres, valable 10 minutes, 5 essais faux au plus, un nouveau code annule le précédent. Il est stocké
  haché. Au plus 5 codes par heure et par numéro ou email, 10 demandes par heure et par IP.

| Réponse | Sens | Action du téléphone |
| --- | --- | --- |
| `202` | Code envoyé | Afficher le clavier de 6 chiffres, dire `targetMasked` à voix haute |
| `200` | Passé en Challenger | Afficher les points confirmés (`GET /me/points`) |
| `422` `code_invalide` (`details.remainingAttempts`) | Code faux | Laisser réessayer |
| `422` `code_expire` | Code périmé | Proposer un nouveau code |
| `429` `trop_d_essais` | 5 essais faux | Demander un nouveau code |
| `429` `trop_de_requetes` | Trop de codes demandés | Réessayer plus tard |
| `409` | Contact déjà lié à un autre compte, ou téléphone déjà lié à un autre contact | Expliquer à voix haute, ne pas réessayer |
| `502` | Email non envoyé (ou SMS en production) | Proposer l'autre canal ou réessayer |

**Rattachement (règle choisie).** Un numéro ou une email n'appartient qu'à un seul compte.
- Contact inconnu : le compte est créé (ou complété : un compte peut avoir un numéro **et** une email).
- Contact déjà lié à un compte Challenger, téléphone encore sans compte : le téléphone **rejoint ce compte**
  (`joinedExistingAccount: true`). Aucune contribution n'est perdue : chaque téléphone garde ses voix et ses avis,
  et le compte additionne les points et la série de tous ses téléphones.
- Téléphone déjà dans un autre compte, ou qui veut un deuxième numéro (ou une deuxième email) : `409`. Fusionner
  deux comptes et changer de contact ne sont pas gérés.
- Retrait du consentement (`DELETE /me`) : le téléphone quitte son compte ; le compte, avec son numéro ou son
  email, est supprimé s'il n'a plus aucun téléphone.

**Points** (`GET /api/v1/me/points`) :

```json
{"confirmedPoints": 20, "pendingPoints": 0, "streakDays": 3, "streakBonusPoints": 2, "contributedToday": true}
```

- Rien n'est crédité à l'envoi : une voix qui passe à `valide` (3 « oui » de personnes différentes, ou un
  linguiste) rapporte **10 points à son auteur** et **2 points à chaque personne qui l'a jugée correcte** (vote « oui » ; un « non » ne
  rapporte rien, même si la voix est finalement validée). Une voix ne crédite jamais deux fois la même personne.
- Un téléphone sans compte a des points **en attente** (`pendingPoints`). Dès qu'il passe Challenger, ils
  deviennent **confirmés** (`confirmedPoints`) et `pendingPoints` retombe à 0. Pour un Challenger, le total réunit
  tous les téléphones du compte. Hors connexion, l'application affiche « en attente » jusqu'à la réponse du serveur.
- **Série de jours** : jours consécutifs, à l'heure de Conakry, avec au moins une voix envoyée ou un avis donné.
  Elle reste en vie tant qu'on a contribué aujourd'hui ou hier. **Bonus** : 1 point par jour à partir du deuxième,
  7 au plus (`streakBonusPoints`). Il est calculé à chaque lecture et affiché à part : il n'est pas ajouté à
  `confirmedPoints`.

## Erreurs

Toutes les erreurs ont le même format ; `code` est stable, `message` est en français (pour les journaux, pas
pour l'utilisateur, qui entend un guide vocal) :

```json
{"error": {"code": "donnees_invalides", "message": "…", "details": {"field": "durationMs"}, "correlation_id": "…"}}
```
