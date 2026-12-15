"""Ce fichier sert à définir les constantes et énumérations métier de KUMA.

Les valeurs envoyées par l'API sont des codes stables en minuscules (`femme`, `ecouter_repeter`) : l'application
mobile les associe à une icône et à un guide vocal, jamais à un texte obligatoire. Les libellés français
servent au back-office et à la documentation, et sont exposés par `GET /api/v1/profile-options`.
"""

from enum import StrEnum


# ---------------------------------------------------------------------------
# Rôles du back-office
# ---------------------------------------------------------------------------
class RoleName(StrEnum):
    """Rôles de la plateforme web (WEB-01, API-13). Les contributeurs n'ont pas de compte ici."""

    SUPER_ADMIN = "Administrateur"
    LINGUIST = "Linguiste"
    COLLABORATOR = "Collaborateur"  # labo, ONG, opérateur (WEB-07) : statistiques, écoute, export


SYSTEM_ACTOR = "Système"


# ---------------------------------------------------------------------------
# Cycle de publication des consignes
# ---------------------------------------------------------------------------
class ContentStatus(StrEnum):
    """Statuts de publication d'une consigne (seules les consignes publiées partent sur les téléphones)."""

    DRAFT = "Brouillon"
    PUBLISHED = "Publié"
    UNPUBLISHED = "Dépublié"
    ARCHIVED = "Archivé"


CONTENT_TRANSITIONS: dict[ContentStatus, set[ContentStatus]] = {
    ContentStatus.DRAFT: {ContentStatus.PUBLISHED, ContentStatus.ARCHIVED},
    ContentStatus.PUBLISHED: {ContentStatus.UNPUBLISHED, ContentStatus.ARCHIVED},
    ContentStatus.UNPUBLISHED: {ContentStatus.PUBLISHED, ContentStatus.ARCHIVED},
    ContentStatus.ARCHIVED: {ContentStatus.DRAFT},
}


# ---------------------------------------------------------------------------
# Consignes (ce qu'on demande au contributeur de dire)
# ---------------------------------------------------------------------------
class PromptKind(StrEnum):
    """Type de consigne : aucune ne demande de savoir lire."""

    REPEAT = "ecouter_repeter"  # écouter une phrase puis la répéter
    DESCRIBE_IMAGE = "decrire_image"  # regarder une image et dire ce qu'on voit
    ANSWER = "repondre_question"  # écouter une question et répondre librement
    FREE_SPEECH = "parole_libre"  # raconter (salutations, proverbe, recette…)


PROMPT_KIND_LABELS: dict[PromptKind, str] = {
    PromptKind.REPEAT: "Écouter et répéter",
    PromptKind.DESCRIBE_IMAGE: "Décrire une image",
    PromptKind.ANSWER: "Répondre à une question",
    PromptKind.FREE_SPEECH: "Parole libre",
}

THEMES: dict[str, str] = {
    "sante": "Santé",
    "marche": "Marché",
    "transport": "Transport",
    "agriculture": "Agriculture et élevage",
    "salutations": "Salutations",
    "famille": "Famille",
    "commerce": "Commerce",
    "nombres": "Nombres et argent",
    "vie_quotidienne": "Vie quotidienne",
    "education": "École et apprentissage",
    "meteo": "Temps et saisons",
    "contes": "Contes et proverbes",
}


# ---------------------------------------------------------------------------
# Profil du contributeur : choisi par icônes, jamais saisi au clavier
# ---------------------------------------------------------------------------
class AgeRange(StrEnum):
    """Tranche d'âge (majeurs uniquement : les mineurs exigent un consentement parental, non géré en V1)."""

    A18_24 = "18_24"
    A25_34 = "25_34"
    A35_49 = "35_49"
    A50_64 = "50_64"
    A65_PLUS = "65_plus"


AGE_RANGE_LABELS: dict[AgeRange, str] = {
    AgeRange.A18_24: "18 à 24 ans",
    AgeRange.A25_34: "25 à 34 ans",
    AgeRange.A35_49: "35 à 49 ans",
    AgeRange.A50_64: "50 à 64 ans",
    AgeRange.A65_PLUS: "65 ans et plus",
}


class Gender(StrEnum):
    """Genre déclaré (facultatif)."""

    FEMALE = "femme"
    MALE = "homme"
    UNSPECIFIED = "non_precise"


GENDER_LABELS: dict[Gender, str] = {Gender.FEMALE: "Femme", Gender.MALE: "Homme", Gender.UNSPECIFIED: "Ne pas dire"}


class Region(StrEnum):
    """Région naturelle de Guinée où la personne a grandi (variations de prononciation)."""

    CONAKRY = "conakry"
    LOWER = "basse_guinee"
    MIDDLE = "moyenne_guinee"
    UPPER = "haute_guinee"
    FOREST = "guinee_forestiere"
    ABROAD = "diaspora"


REGION_LABELS: dict[Region, str] = {
    Region.CONAKRY: "Conakry",
    Region.LOWER: "Basse-Guinée",
    Region.MIDDLE: "Moyenne-Guinée",
    Region.UPPER: "Haute-Guinée",
    Region.FOREST: "Guinée forestière",
    Region.ABROAD: "Hors de Guinée",
}


class ConsentMethod(StrEnum):
    """Façon dont le consentement a été donné, après écoute de l'explication vocale."""

    VOICE = "vocal"  # la personne a dit « oui » : l'enregistrement est conservé (POST /me/consent-audio)
    BUTTON = "bouton"  # la personne a appuyé sur le gros bouton vert


# ---------------------------------------------------------------------------
# Enregistrements et validation communautaire
# ---------------------------------------------------------------------------
class RecordingStatus(StrEnum):
    """Cycle de vie d'un enregistrement."""

    PENDING = "en_attente"  # reçu, en attente d'écoutes
    VALIDATED = "valide"  # confirmé par la communauté ou un linguiste
    REJECTED = "rejete"  # inexploitable
    WITHDRAWN = "retire"  # le contributeur a retiré son consentement : audio supprimé


class Vote(StrEnum):
    """Avis d'un auditeur : « oui, c'est bien dit » / « non »."""

    YES = "oui"
    NO = "non"


class RejectionReason(StrEnum):
    """Raison d'un « non », choisie par icône."""

    NOISE = "bruit"
    WRONG_LANGUAGE = "mauvaise_langue"
    SILENCE = "silence"
    UNCLEAR = "incomprehensible"
    OFF_PROMPT = "consigne_non_respectee"
    OTHER = "autre"


REJECTION_REASON_LABELS: dict[RejectionReason, str] = {
    RejectionReason.NOISE: "Trop de bruit",
    RejectionReason.WRONG_LANGUAGE: "Ce n'est pas la bonne langue",
    RejectionReason.SILENCE: "On n'entend rien",
    RejectionReason.UNCLEAR: "Incompréhensible",
    RejectionReason.OFF_PROMPT: "Ne correspond pas à la consigne",
    RejectionReason.OTHER: "Autre",
}


class SyncResult(StrEnum):
    """Résultat d'un élément envoyé par la file hors connexion du téléphone."""

    ACCEPTED = "accepte"  # nouveau, enregistré
    ALREADY_RECEIVED = "deja_recu"  # renvoi d'un élément déjà reçu : le téléphone peut le supprimer
    REFUSED = "refuse"  # définitivement refusé (voir `code`) : ne pas renvoyer


# ---------------------------------------------------------------------------
# Mode Challenger et points
# ---------------------------------------------------------------------------
class ContributorMode(StrEnum):
    """Parcours du contributeur (cahier des charges §2)."""

    SIMPLE = "simple"  # sans compte
    CHALLENGER = "challenger"  # compte par téléphone ou e-mail, points, série


class CodeChannel(StrEnum):
    """Canal d'envoi du code de confirmation."""

    SMS = "sms"
    EMAIL = "email"


class RewardKind(StrEnum):
    """Origine des points (CHA-05, CHA-06)."""

    RECORDING = "enregistrement"  # 10 points si la voix est validée
    VALIDATION = "validation"  # 2 points si l'avis va dans le sens de la décision finale
    STREAK = "serie"  # bonus de jours consécutifs, suit le sort de la voix qui a prolongé la série


class RewardStatus(StrEnum):
    """État des points (CHA-07)."""

    PENDING = "en_attente"
    CONFIRMED = "confirme"
    CANCELLED = "annule"


class AccountResult(StrEnum):
    """Issue de la confirmation d'un compte Challenger."""

    CREATED = "compte_cree"  # ce téléphone devient le compte
    MERGED = "fusionne"  # le compte existait (autre téléphone) : ce téléphone y est rattaché
    ALREADY = "deja_challenger"


# ---------------------------------------------------------------------------
# Guides vocaux : tout ce que l'application dit à voix haute
# ---------------------------------------------------------------------------
VOICE_GUIDE_KEYS: dict[str, str] = {
    "bienvenue": "Bienvenue, votre voix est précieuse",
    "choisir_langue": "Choisissez votre langue",
    "explication_consentement": "Ce que nous faisons de votre voix, et votre droit de retrait",
    "demande_consentement": "Acceptez-vous ? Dites oui ou appuyez sur le bouton vert",
    "choisir_age": "Quel âge avez-vous ?",
    "choisir_genre": "Êtes-vous une femme ou un homme ?",
    "choisir_region": "Où avez-vous grandi ?",
    "appuyer_pour_parler": "Appuyez sur le micro et parlez",
    "reecouter": "Écoutez votre enregistrement",
    "valider_ou_recommencer": "C'est bien ? Envoyez ou recommencez",
    "envoye": "Merci, c'est envoyé",
    "garde_hors_connexion": "Pas de réseau : c'est gardé, on l'enverra plus tard",
    "ecouter_et_juger": "Écoutez : est-ce bien dit ?",
    "merci": "Merci pour votre aide",
    "retrait_confirme": "Vos enregistrements ont été supprimés",
    "invitation_challenger": "Relevez le défi : gagnez des points avec un compte",
    "taper_numero": "Tapez votre numéro de téléphone",
    "taper_code": "Tapez le code reçu par SMS",
    "points_gagnes": "Bravo, vous avez gagné des points",
    "serie_continue": "Vous parlez chaque jour : points en plus",
    "autoriser_micro": "Appuyez sur Autoriser pour utiliser le micro",
    "installer_app": "Ajoutez l'application sur votre écran d'accueil",
}


# ---------------------------------------------------------------------------
# Journal d'audit
# ---------------------------------------------------------------------------
class LogLevel(StrEnum):
    """Niveaux de criticité du journal d'audit."""

    INFO = "Info"
    WARNING = "Avertissement"
    CRITICAL = "Critique"


class AuditAction(StrEnum):
    """Types d'actions tracées dans le journal d'audit."""

    LOGIN = "Connexion"
    CREATE = "Création"
    UPDATE = "Modification"
    DELETE = "Suppression"
    PUBLISH = "Publication"
    UNPUBLISH = "Dépublication"
    ARCHIVE = "Archivage"
    EXPORT = "Export"
    STATUS = "Changement de statut"


ID_PREFIXES = {
    "audit": "LG",
}
