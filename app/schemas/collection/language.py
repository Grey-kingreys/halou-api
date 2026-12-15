"""Ce fichier sert à définir les schémas des langues, des guides vocaux et des listes de choix."""

from pydantic import Field

from app.schemas.common.base import InputModel, ORMModel


class LanguageOut(ORMModel):
    """Langue proposée sur l'écran d'accueil (un gros bouton de couleur par langue)."""

    code: str = Field(examples=["fuf"])
    name: str = Field(examples=["Pular"])
    native_name: str = Field(examples=["Pulaar"])
    color: str = Field(examples=["#2E7D32"])
    name_audio_url: str = Field(
        description="Audio du nom de la langue, dit dans la langue (écran « Choisissez votre langue »).",
        examples=["/media/languages/fuf/name-3fa9c1.mp3"],
    )


class LanguageAdminOut(LanguageOut):
    """Langue vue par le back-office (`nameAudioUrl` est vide tant que l'audio n'est pas envoyé)."""

    name_audio_url: str | None = Field(default=None, description="Audio du nom de la langue, ou null s'il manque.")
    is_active: bool
    sort_order: int


class LanguageCreate(InputModel):
    """Ajout d'une langue (code ISO 639-3)."""

    code: str = Field(min_length=2, max_length=8, pattern=r"^[a-z]{2,8}$", examples=["kpe"])
    name: str = Field(min_length=2, max_length=80)
    native_name: str = Field(min_length=2, max_length=80)
    color: str = Field(default="#2E7D32", pattern=r"^#[0-9A-Fa-f]{6}$")
    is_active: bool = Field(
        default=False, description="Une langue naît en brouillon : l'activer demande l'audio de son nom."
    )
    sort_order: int = Field(default=0, ge=0, le=1000)


class LanguageUpdate(InputModel):
    """Modification partielle d'une langue."""

    not_nullable = frozenset({"name", "native_name", "color", "is_active", "sort_order"})

    name: str | None = Field(default=None, min_length=2, max_length=80)
    native_name: str | None = Field(default=None, min_length=2, max_length=80)
    color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)


class VoiceGuideOut(ORMModel):
    """Guide vocal d'une langue."""

    key: str = Field(examples=["appuyer_pour_parler"])
    audio_url: str = Field(examples=["/media/guides/fuf/appuyer-pour-parler-3fa9c1.ogg"])
    transcript: str | None = None


class Option(ORMModel):
    """Choix affiché par une icône et annoncé par un guide vocal."""

    code: str = Field(description="Valeur à renvoyer à l'API.", examples=["femme"])
    label: str = Field(description="Libellé français (back-office, accessibilité).", examples=["Femme"])
    icon: str = Field(description="Clé d'icône côté application.", examples=["genre-femme"])
    voice_guide_key: str | None = Field(default=None, description="Clé du guide vocal qui annonce ce choix.")


class ProfileOptionsOut(ORMModel):
    """Toutes les listes de choix de l'application : rien n'est à saisir au clavier."""

    age_ranges: list[Option]
    genders: list[Option]
    regions: list[Option]
    consent_methods: list[Option]
    rejection_reasons: list[Option]
    prompt_kinds: list[Option]
    themes: list[Option]
    voice_guide_keys: dict[str, str] = Field(description="Clés des guides vocaux attendus, et ce qu'ils disent.")


class LanguagePackOut(ORMModel):
    """Paquet hors connexion d'une langue : à télécharger une fois en Wi-Fi, puis tout fonctionne sans réseau."""

    language: LanguageOut
    voice_guides: dict[str, str] = Field(description="Clé du guide vocal → URL du fichier audio.")
    missing_voice_guides: list[str] = Field(
        description="Guides pas encore enregistrés : l'application affiche l'icône seule."
    )
    options: ProfileOptionsOut
    consent_version: str
