"""Ce fichier sert à définir les constantes et énumérations métier de Kumakaan.

Les valeurs envoyées par l'API sont des codes stables en minuscules (`femme`, `ecouter_repeter`) : l'application
mobile les associe à une icône et à un guide vocal, jamais à un texte obligatoire. Les libellés français
servent au back-office et à la documentation, et sont exposés par `GET /api/v1/profile-options`.
"""

from enum import StrEnum


# ---------------------------------------------------------------------------
# Rôles du back-office
# ---------------------------------------------------------------------------
class RoleName(StrEnum):
    """Rôles du back-office (les contributeurs de l'application n'ont pas de compte)."""

    SUPER_ADMIN = "Super-administrateur"
    LINGUIST = "Linguiste"
    ANALYST = "Analyste"
    COLLABORATOR = "Collaborateur"  # lab, NGO or operator that funds campaigns (its own space, not the admin one)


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
    "salutations": "Salutations",
    "famille": "Famille",
    "sante": "Santé",
    "agriculture": "Agriculture et élevage",
    "commerce": "Commerce et marché",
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


# A recording with one of these statuses no longer counts as "mission done": the person may record it again.
MISSION_FREED_BY = (RecordingStatus.REJECTED, RecordingStatus.WITHDRAWN)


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


# ---------------------------------------------------------------------------
# Moderation and fraud
# ---------------------------------------------------------------------------
class FlagReason(StrEnum):
    """Why a voice is flagged."""

    SPLIT_VOTES = "avis_partages"  # at least one "no" and at least one "yes"
    MANUAL = "signalement"  # flagged by an administrator


class FlagStatus(StrEnum):
    """State of a flagged voice."""

    OPEN = "ouvert"
    RESOLVED = "traite"


class FlagDecision(StrEnum):
    """Moderation decision on a flagged voice."""

    KEEP = "garder"
    REMOVE = "retirer"  # same effect as a withdrawal by its author: audio deleted, never exported


class SuspicionReason(StrEnum):
    """Why a contributor account looks suspicious, from the most to the least serious."""

    DAILY_VOLUME = "volume_journalier"
    REJECTION_RATE = "taux_de_rejet"
    SAME_DURATION = "durees_identiques"


class ContributorMode(StrEnum):
    """Parcours d'un contributeur : sans compte (simple) ou avec un compte rattaché à un téléphone ou un email."""

    SIMPLE = "simple"
    CHALLENGER = "challenger"


class VerificationChannel(StrEnum):
    """Canal d'envoi du code de confirmation Challenger."""

    SMS = "sms"  # simulé : le code est journalisé, jamais envoyé
    EMAIL = "email"


class PointKind(StrEnum):
    """Origine d'une ligne de points."""

    RECORDING = "enregistrement"  # voix validée, créditée à son auteur
    LISTENING = "ecoute"  # avis donné sur une voix qui a ensuite été validée, crédité à l'auditeur
    REDEMPTION = "echange"  # points spent on a reward (negative line)
    REFUND = "remboursement"  # points given back when an administrator refuses the exchange


# ---------------------------------------------------------------------------
# Rewards: offers and point exchanges
# ---------------------------------------------------------------------------
class RewardKind(StrEnum):
    """What a reward offer gives."""

    AIRTIME = "credit"  # phone credit
    DATA = "data"  # mobile data bundle
    OTHER = "autre"


class MobileOperator(StrEnum):
    """Mobile operators of Guinea that can serve a reward."""

    ORANGE = "orange"
    MTN = "mtn"
    CELLCOM = "cellcom"


class RedemptionStatus(StrEnum):
    """State of a point exchange request."""

    PENDING = "en_attente"
    SERVED = "servie"  # in the demo nothing is actually sent
    REFUSED = "refusee"  # the points are given back


# ---------------------------------------------------------------------------
# Collaborator campaigns (a lab, an NGO or an operator funds a collection)
# ---------------------------------------------------------------------------
class CampaignStatus(StrEnum):
    """Life of a campaign: written by its collaborator, then opened and closed by an administrator."""

    DRAFT = "brouillon"  # the collaborator can still change it
    SUBMITTED = "soumise"  # waiting for an administrator
    ACTIVE = "active"  # collection under way
    FINISHED = "terminee"  # closed (goal reached, dates over, or turned down)


CAMPAIGN_OWNER_TRANSITIONS: dict[CampaignStatus, set[CampaignStatus]] = {
    CampaignStatus.DRAFT: {CampaignStatus.SUBMITTED},
}
"""Changes a collaborator can make to their own campaign."""

CAMPAIGN_ADMIN_TRANSITIONS: dict[CampaignStatus, set[CampaignStatus]] = {
    CampaignStatus.SUBMITTED: {CampaignStatus.ACTIVE, CampaignStatus.FINISHED},
    CampaignStatus.ACTIVE: {CampaignStatus.FINISHED},
}
"""Changes an administrator can make to any campaign."""


class SyncResult(StrEnum):
    """Résultat d'un élément envoyé par la file hors connexion du téléphone."""

    ACCEPTED = "accepte"  # nouveau, enregistré
    ALREADY_RECEIVED = "deja_recu"  # renvoi d'un élément déjà reçu : le téléphone peut le supprimer
    REFUSED = "refuse"  # définitivement refusé (voir `code`) : ne pas renvoyer


# ---------------------------------------------------------------------------
# Guides vocaux : les 4 phrases dites aux personnes sans compte, enregistrées par langue
# ---------------------------------------------------------------------------
VOICE_GUIDE_KEYS: dict[str, str] = {
    "choisir_langue": "Choix de la langue : invitation à choisir cette langue",
    "consentement": "Consentement : explication et question",
    "aucune_mission": "Aucune mission pour le moment",
    "consigne_mission": "Consigne pour faire une mission",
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
