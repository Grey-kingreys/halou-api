# Quelles données collecter ?

Objectif : un jeu de données vocal **utile** (reconnaissance et synthèse de la parole, traduction) et
**représentatif** (toutes les générations, femmes et hommes, toutes les régions), sans exposer les personnes.

## Ce que l'API collecte

### 1. La voix, et ce qu'elle dit

| Donnée | Pourquoi | Où |
| --- | --- | --- |
| Fichier audio (format d'origine) | Matière première | `storage/recordings/<langue>/<AAAA>/<MM>/<id>.<ext>` (privé) |
| Durée, format, taille, SHA-256 | Contrôle qualité et intégrité | `recordings` |
| Langue | Classer le jeu de données | `recordings.language_code` |
| Consigne (type, thème, texte dans la langue, traduction française) | Associer la voix à un texte : indispensable pour entraîner un modèle | `prompts` |
| Transcription (linguiste) | Pour la parole libre et les réponses, où le texte n'est pas connu d'avance | `recordings.transcription` |
| Date d'enregistrement (heure du téléphone) et de réception | Traçabilité, synchronisation | `recordings` |

### 2. La diversité des locuteurs (facultatif, par icônes)

| Donnée | Valeurs | Pourquoi |
| --- | --- | --- |
| Tranche d'âge | 18-24, 25-34, 35-49, 50-64, 65+ | Les voix âgées sont rares dans les jeux de données : il faut les suivre pour les équilibrer |
| Genre | femme, homme, ne pas dire | Éviter un modèle qui comprend mal les femmes |
| Région | Conakry, Basse, Moyenne, Haute-Guinée, Guinée forestière, hors de Guinée | Accents et variantes |
| Variante locale | Texte libre court, facultatif (ex. « Labé ») | Dialectologie |

Ce profil est **figé dans chaque enregistrement** au moment où il est fait : le jeu de données reste exact si la
personne modifie son profil ensuite. Le tableau de bord (`GET /admin/dashboard`) montre la répartition par
genre, âge et région pour corriger les déséquilibres pendant la collecte.

### 3. La qualité, par la communauté

| Donnée | Pourquoi |
| --- | --- |
| Avis « oui / non » d'autres locuteurs, raison d'un « non » (bruit, mauvaise langue, silence, incompréhensible, hors consigne) | Valider à grande échelle sans linguiste pour chaque voix |
| Décision et note d'un linguiste | Trancher les cas douteux, contrôler un échantillon |

### 4. Le consentement

| Donnée | Pourquoi |
| --- | --- |
| Méthode (« oui » dit ou bouton vert), version de l'explication écoutée, date | Prouver un consentement éclairé, même sans signature écrite |
| Audio du « oui » (consentement vocal) | Preuve, adaptée aux personnes qui ne savent pas écrire |
| Date de retrait | Le retrait supprime les voix du serveur et les exclut de tout export |

### 5. Le compte Challenger (seulement si la personne le demande)

| Donnée | Pourquoi |
| --- | --- |
| Numéro de téléphone (E.164) **ou** adresse e-mail, confirmé par un code | Retrouver ses points sur un autre téléphone, recevoir une récompense |
| Points (en attente, confirmés, annulés) | Récompenser les voix validées et les avis justes |

Le numéro n'est jamais exporté ni montré en clair (masqué dans l'API). Il est effacé au retrait du consentement.

## Ce que l'API ne collecte pas

- Dans le parcours simple : ni nom, ni numéro, ni e-mail, ni pièce d'identité. Le schéma d'inscription refuse
  tout champ inconnu.
- Ni position GPS : la région est déclarée, pas mesurée.
- Ni identifiant matériel du téléphone (IMEI) : le téléphone reçoit un jeton aléatoire dont seule l'empreinte est gardée.
- Ni voix de mineurs en V1 : il faudrait un consentement parental, pas encore prévu.

## Export

- `GET /admin/exports/huggingface.zip?languageCode=fuf` : archive « audiofolder » (audios + `metadata.csv` par
  partie + fiche `README.md`), découpée en train / validation / test **par locuteur** (une personne n'est que
  dans une partie), de façon stable d'un export à l'autre. `speaker_id` est pseudonyme.
- `GET /admin/exports/dataset.csv` : manifeste CSV pour Excel.

Les deux exigent la permission `dataset:export`, sont tracés au journal et n'incluent jamais les voix retirées.

## Points à trancher avec l'équipe

1. **Licence du jeu de données** (ex. CC BY 4.0 comme Common Voice) : elle doit être dite dans l'explication
   vocale du consentement (`CONSENT_VERSION` à changer à chaque modification).
2. **Mineurs** : les inclure suppose un parcours de consentement parental.
3. **Conversion audio** : les fichiers sont gardés dans leur format d'origine ; une tâche de fond pourra produire
   du WAV 16 kHz mono pour l'entraînement (ffmpeg).
4. **Durée de conservation** des voix rejetées.
