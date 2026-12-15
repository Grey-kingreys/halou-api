# Cahier des charges : état de l'API

Référence : « KUMAKAAN, la voix de nos langues : fonctionnalités » (hackathon ODC, décembre 2026).
Choix technique de l'équipe : l'API est en **FastAPI** (et non NestJS), la PWA et la plateforme web en Next.js.

Légende : ✅ fait et testé · 🟡 partiel · ⬜ pas commencé · 📱 côté PWA (l'API fournit ce qu'il faut).

## Parcours simple

| ID | Niveau | État | Côté API |
| --- | --- | --- | --- |
| SIM-01 Accueil vocal | Socle | ✅ | `GET /languages` (nom, nom natif, couleur), audios d'interface du paquet |
| SIM-02 Consentement vocal | Socle | ✅ | version et date du consentement gardées (`consent.version`, `consent.givenAt`) |
| SIM-03 « Oui » dit à voix haute | Bonus | ✅ | `method: "vocal"` + `POST /me/consent-audio` |
| SIM-04 Identifiant anonyme | Socle | ✅ | UUID et secret créés sur le téléphone, synchronisés par `POST /contributors` |
| SIM-05 Missions sans lecture | Socle | ✅ | mission = image + consigne audio dans la langue |
| SIM-06, SIM-07, SIM-08 | Socle | 📱 | `attempts` (essais avant de garder) enregistré avec la voix |
| SIM-09 Écouter et juger | Socle | ✅ | `GET /validation-tasks`, `POST /validations` |
| SIM-10 Profil par pictogrammes | Bonus | ✅ | `GET /profile-options` (codes, icônes, audios) |

## Mode Challenger

| ID | Niveau | État | Côté API |
| --- | --- | --- | --- |
| CHA-01 Bouton Challenger | Socle | 📱 | audio d'interface `invitation_challenger` |
| CHA-02 Compte par téléphone ou e-mail | Socle | ✅ | `POST /challenger/code`, `POST /challenger/verify` ; SMS simulé (`devCode`) |
| CHA-03 Rattachement des contributions | Socle | ✅ | compte ouvert sur le téléphone utilisé ; second téléphone fusionné |
| CHA-04 Profil complet | Socle | ✅ | `PATCH /me` (langue, région, âge, genre) |
| CHA-05 Points | Socle | ✅ | 10 par voix validée, 2 par avis juste |
| CHA-06 Série de jours | Socle | ✅ | bonus +2 par jour, plafonné à 10, jours à l'heure de Conakry |
| CHA-07 Points en attente | Socle | ✅ | `GET /me/rewards` : `pointsPending` / `pointsConfirmed` |
| CHA-08 Niveaux et classement | Bonus | ⬜ | |
| CHA-09 Catalogue d'échange | Bonus | ⬜ | |

## PWA

| ID | Niveau | État | Côté API |
| --- | --- | --- | --- |
| MOB-01 Lot hors connexion | Socle | ✅ | `POST /missions/batch` |
| MOB-02 Contrôle sur place | Socle | 📱 | l'API revérifie format et durée, garde `levelDbfs` |
| MOB-03 File d'envoi | Socle | ✅ | WebM/Opus et MP4/AAC reconnus |
| MOB-04 Suivi des envois | Socle | ✅ | `result` de chaque envoi, `POST /sync/status` |
| MOB-05 Envoi sans doublon | Socle | ✅ | UUID du téléphone, idempotence |
| MOB-06 Audios d'interface en cache | Socle | ✅ | `GET /languages/{code}/pack` |
| MOB-07, MOB-08 | Socle | 📱 | audios `installer_app`, `autoriser_micro` |

## Plateforme web

| ID | Niveau | État | Côté API |
| --- | --- | --- | --- |
| WEB-01 Connexion à deux rôles | Socle | ✅ | Administrateur, Collaborateur (+ Linguiste pour le contrôle des voix) |
| WEB-02 Statistiques | Socle | ✅ | `GET /admin/dashboard` : heures collectées et validées par langue, région, genre, âge, parcours |
| WEB-03 Gestion des missions | Socle | ✅ | `/admin/prompts` : image, `PUT …/audios/{langue}`, quota |
| WEB-04 Export Hugging Face | Socle | ✅ | `GET /admin/exports/huggingface.zip` (audiofolder, découpage par locuteur) |
| WEB-05 Modération et fraude | Bonus | 🟡 | contrôle linguiste, votes sur soi impossibles ; reste : signalements, détection d'entente |
| WEB-06 Catalogue de récompenses | Bonus | ⬜ | |
| WEB-07 Espace collaborateur | Maquette | 🟡 | rôle Collaborateur (écoute, statistiques, export) |

## Règles métier

| ID | Niveau | État | Détail |
| --- | --- | --- | --- |
| API-01 Quota par mission | Socle | ✅ | par langue, 5 par défaut ; voix reçues + réservations en cours |
| API-02 Pas de répétition | Socle | ✅ | contrainte unique (mission, langue, contributeur) |
| API-03 Lots réservés 48 h | Socle | ✅ | réservation expirée = place libérée |
| API-04 Priorité aux trous | Socle | ✅ | couverture de la mission, puis genre et région du contributeur |
| API-05 Missions par thème | Socle | ✅ | santé, marché, transport, agriculture (+ autres) |
| API-06 Réception idempotente | Socle | ✅ | |
| API-07 Synchronisation | Socle | ✅ | identité, voix, votes |
| API-08 Validation à 2 votes | Socle | ✅ | `VALIDATION_VOTES_REQUIRED=2` |
| API-09 Comptes Challenger | Socle | ✅ | code HMAC, 10 min, 5 essais |
| API-10 Fusion anonyme → Challenger | Socle | ✅ | votes sur soi et doublons retirés |
| API-11 Crédit à la validation | Socle | ✅ | journal des points (`reward_events`) |
| API-12 Échanges | Bonus | ⬜ | |
| API-13 Authentification plateforme | Socle | ✅ | JWT, verrouillage après 5 échecs |
| API-14 Statistiques et export | Socle | ✅ | |
| API-15 Campagnes | Maquette | ⬜ | |

## Écarts assumés

- **Avis récompensés seulement s'ils sont justes.** Le cahier des charges donne 2 points par validation faite ;
  l'API ne les confirme que si l'avis va dans le sens de la décision finale, pour qu'on ne gagne rien en
  votant au hasard (même logique que la règle anti-bruit de CHA-05).
- **Une mission est commune aux langues**, avec un quota et un compteur par langue ; une personne bilingue
  peut décrire la même image dans deux langues (deux réservations distinctes).
- **Rôle Linguiste** en plus d'Administrateur et Collaborateur : il contrôle et transcrit les voix sans accès aux
  comptes ni à l'export.
