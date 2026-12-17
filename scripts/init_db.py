"""Ce fichier sert à initialiser la base : migrations, rôles, compte super-administrateur et les trois langues (avec l'audio de leur nom).

Usage : `uv run python scripts/init_db.py` (idempotent : peut être relancé sans risque).
Lancé automatiquement à chaque démarrage du conteneur (docker/Dockerfile.api), avant le serveur.
Variables : ADMIN_EMAIL, ADMIN_PASSWORD (obligatoire hors développement tant qu'aucun super-administrateur n'existe),
ADMIN_NAME. Si DEMO_MISSIONS=true, crée aussi les missions de démonstration (scripts/seed_missions.py). Dès qu'un super-administrateur existe, aucun compte n'est créé ni modifié.
"""

import asyncio
import os
import shutil
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.core.config import settings
from app.core.constants import RoleName
from app.core.security import hash_password
from app.database.models.common.user import User
from app.database.repositories.collection.language_repository import LanguageRepository
from app.database.repositories.common.user_repository import RoleRepository, UserRepository
from app.database.session import dispose_engine, session_scope
from scripts.seed_missions import ensure_demo_missions


ROLE_DESCRIPTIONS = {
    RoleName.SUPER_ADMIN: "Accès complet : langues, consignes, voix, export, comptes et journal",
    RoleName.LINGUIST: "Langues et guides vocaux, consignes, contrôle et transcription des voix",
    RoleName.ANALYST: "Tableau de bord, écoute, contributeurs et export du jeu de données",
    RoleName.COLLABORATOR: "Labo, ONG ou opérateur : ses campagnes et des échantillons de voix validées",
}

# Codes ISO 639-3 : fuf = Pular (Fouta-Djalon), sus = Soussou, emk = Malinké (maninkakan oriental), kpl = Kpelé
# Kpelé starts inactive: a language needs the audio of its name to be activated (upload it in the back office)
LANGUAGES = (
    {"code": "fuf", "name": "Pular", "native_name": "Pulaar", "color": "#2E7D32", "sort_order": 1},
    {"code": "sus", "name": "Soussou", "native_name": "Sosoxui", "color": "#1565C0", "sort_order": 2},
    {"code": "emk", "name": "Malinké", "native_name": "Maninkakan", "color": "#EF6C00", "sort_order": 3},
    {"code": "kpl", "name": "Kpelé", "native_name": "Kpɛlɛ", "color": "#6A1B9A", "sort_order": 4, "is_active": False},
)

# Audio of each language name, said in the language (recorded by the team, copied from the PWA)
NAME_AUDIO_DIR = Path(__file__).resolve().parent / "demo_audio"

DEV_ADMIN_PASSWORD = "ChangeMoi!2026"


def admin_password(value: str | None) -> str:
    """Choisit le mot de passe du super-administrateur initial.

    Args:
        value: contenu de ADMIN_PASSWORD (peut être absent).

    Returns:
        Le mot de passe à utiliser.

    Raises:
        SystemExit: hors développement, mot de passe absent, trop court ou égal à celui du dépôt (public).
    """
    if settings.ENVIRONMENT in ("development", "test"):
        return value or DEV_ADMIN_PASSWORD
    if not value or len(value) < settings.PASSWORD_MIN_LENGTH or value == DEV_ADMIN_PASSWORD:
        sys.exit(
            f"ADMIN_PASSWORD obligatoire hors développement ({settings.PASSWORD_MIN_LENGTH} caractères minimum, "
            "différent de celui du dépôt)."
        )
    return value


async def ensure_roles_and_admin() -> None:
    """Crée les rôles, les langues et le compte super-administrateur manquants."""
    async with session_scope() as session:
        roles = RoleRepository(session)
        for name, description in ROLE_DESCRIPTIONS.items():
            if await roles.get_by_name(name) is None:
                await roles.create(name=str(name), description=description, permission_overrides={})
        languages = LanguageRepository(session)
        for language in LANGUAGES:
            existing = await languages.get(language["code"])
            if existing is None:
                existing = await languages.create(**language)
            source = NAME_AUDIO_DIR / f"{language['code']}.mp3"
            if existing.name_audio_url is None and source.exists():
                target = settings.MEDIA_ROOT / "languages" / language["code"]
                try:
                    target.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target / "name.mp3")
                except OSError as error:
                    # A media volume not writable must not block startup: the audio can be uploaded later
                    print(
                        f"Audio du nom de la langue {language['code']} non copié ({error}) : vérifier le volume média."
                    )
                    continue
                await languages.update(
                    existing, name_audio_url=f"{settings.MEDIA_URL}/languages/{language['code']}/name.mp3"
                )
        users = UserRepository(session)
        admin_role = await roles.get_by_name(RoleName.SUPER_ADMIN)
        assert admin_role is not None
        has_super_admin = (
            await session.execute(select(User.id).where(User.role_id == admin_role.id).limit(1))
        ).first() is not None
        email = os.environ.get("ADMIN_EMAIL", "admin@kumakaan.gn").lower()
        if not has_super_admin and await users.get_by_email(email) is None:
            password = admin_password(os.environ.get("ADMIN_PASSWORD"))
            await users.create(
                email=email,
                full_name=os.environ.get("ADMIN_NAME", "Administrateur Koumakaan"),
                hashed_password=hash_password(password),
                role_id=admin_role.id,
            )
            print(f"Compte super-administrateur créé : {email}")
    if settings.DEMO_MISSIONS:
        # Only missions: never demo contributors, voices, votes or back-office account (those stay in seed_demo.py)
        created = await ensure_demo_missions()
        print(f"Missions de démonstration : {created} créée(s).")
    await dispose_engine()


def main() -> None:
    """Applique les migrations puis crée les rôles, les langues et le super-administrateur."""
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    asyncio.run(ensure_roles_and_admin())
    print("Base de données initialisée.")


if __name__ == "__main__":
    main()
