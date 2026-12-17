"""Ce fichier sert à fournir la configuration et les fixtures communes des tests (base, comptes, client HTTP).

Par défaut les tests tournent sur SQLite (aucun service requis). Pour PostgreSQL :
`TEST_DATABASE_URL=postgresql+asyncpg://kumakaan:kumakaan@localhost:5432/kumakaan_test uv run pytest`
"""

import io
import os
import tempfile
import uuid
import wave
from collections.abc import AsyncIterator
from pathlib import Path


_DB_FILE = Path(tempfile.gettempdir()) / "kumakaan_test.sqlite3"
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL_OVERRIDE": os.environ.get("TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{_DB_FILE}",
        "SECRET_KEY": "test-secret-key-test-secret-key-test-secret-key-0123456789",
        "LOG_LEVEL": "WARNING",
        "VALIDATION_VOTES_REQUIRED": "3",  # fixed here so a local .env cannot change the consensus under test
        "MEDIA_ROOT": str(Path(tempfile.gettempdir()) / "kumakaan_test_media"),
        "RECORDINGS_ROOT": str(Path(tempfile.gettempdir()) / "kumakaan_test_recordings"),
    }
)

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from pwdlib import PasswordHash  # noqa: E402
from pwdlib.hashers.argon2 import Argon2Hasher  # noqa: E402
from sqlalchemy import select  # noqa: E402

import app.core.security as security  # noqa: E402
import app.database.models as m  # noqa: E402
from app.core.constants import ContentStatus, PromptKind, RoleName  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import engine, session_scope  # noqa: E402
from app.services.collection.contributor_service import hash_device_token  # noqa: E402


# Argon2 est volontairement lent (~0,1 s par hachage ou vérification) : c'est ce qui protège les mots de passe.
# En test, on garde Argon2 mais au coût minimal, sinon chaque test paie ~0,7 s de calcul inutile.
# Le vrai réglage reste vérifié par tests/unit/test_securite.py (PRODUCTION_HASHER).
PRODUCTION_HASHER = security._hasher
security._hasher = PasswordHash((Argon2Hasher(time_cost=1, memory_cost=1024, parallelism=1),))
security._DUMMY_HASH = security.hash_password("compte-inexistant")


# --- Niveaux de tests ---------------------------------------------------------------------------------------------
# Le dossier d'un test décide de son niveau : `uv run pytest -m unit` ne lance que les tests unitaires, etc.
LEVELS = ("unit", "integration", "regression", "contract", "a_faire")
_DATABASE_FIXTURES = {
    "db",
    "seeded",
    "client",
    "admin_headers",
    "linguist_headers",
    "analyst_headers",
    "collaborator_headers",
    "device",
}


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Pose le marqueur de niveau selon le dossier, et interdit la base aux tests unitaires.

    Args:
        config: configuration de pytest.
        items: tests collectés.

    Raises:
        pytest.UsageError: test unitaire qui demande la base ou le client HTTP (il doit aller dans integration/).
    """
    for item in items:
        parts = item.path.relative_to(config.rootpath).parts
        level = next((part for part in parts[1:2] if part in LEVELS), None)
        if level:
            item.add_marker(getattr(pytest.mark, level))
        used = _DATABASE_FIXTURES & set(getattr(item, "fixturenames", ()))
        if level == "unit" and used:
            raise pytest.UsageError(
                f"{item.nodeid} : un test unitaire n'utilise ni base ni HTTP ({', '.join(sorted(used))}). "
                "Déplacez-le dans tests/integration/."
            )


SOUSSOU_PROMPT = "00000000-0000-4000-8000-0000000000a1"
PASSWORD = "MotDePasse!Test2026"
ADMIN_EMAIL = "admin@test.gn"
LINGUIST_EMAIL = "linguiste@test.gn"
ANALYST_EMAIL = "analyste@test.gn"
COLLABORATOR_EMAIL = "collaborateur@test.gn"


@pytest.fixture
async def db() -> AsyncIterator[None]:
    """Crée un schéma vierge pour le test."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
async def seeded(db: None) -> None:
    """Charge les trois rôles, un compte par rôle, les trois langues et des consignes publiées."""
    async with session_scope() as s:
        roles = {}
        for name in RoleName:
            roles[name] = m.Role(name=str(name), permission_overrides={})
            s.add(roles[name])
        await s.flush()
        for email, name, role in (
            (ADMIN_EMAIL, "Admin Test", RoleName.SUPER_ADMIN),
            (LINGUIST_EMAIL, "Mariama Diallo", RoleName.LINGUIST),
            (ANALYST_EMAIL, "Sekou Camara", RoleName.ANALYST),
            (COLLABORATOR_EMAIL, "ONG Santé Test", RoleName.COLLABORATOR),
        ):
            s.add(m.User(email=email, full_name=name, hashed_password=hash_password(PASSWORD), role_id=roles[role].id))
        s.add_all(
            [
                m.Language(
                    code="fuf",
                    name="Pular",
                    native_name="Pulaar",
                    color="#2E7D32",
                    sort_order=1,
                    name_audio_url="/media/languages/fuf/name.mp3",
                ),
                m.Language(
                    code="sus",
                    name="Soussou",
                    native_name="Sosoxui",
                    color="#1565C0",
                    sort_order=2,
                    name_audio_url="/media/languages/sus/name.mp3",
                ),
                m.Language(
                    code="emk",
                    name="Malinké",
                    native_name="Maninkakan",
                    color="#EF6C00",
                    sort_order=3,
                    name_audio_url="/media/languages/emk/name.mp3",
                ),
            ]
        )
        await s.flush()
        for index in range(3):
            s.add(
                m.Prompt(
                    id=f"00000000-0000-4000-8000-00000000000{index}",
                    language_code="fuf",
                    kind=PromptKind.DESCRIBE_IMAGE,
                    theme="vie_quotidienne",
                    audio_url=f"/media/prompts/fuf/consigne-{index}.ogg",
                    image_url=f"/media/prompts/fuf/images/image-{index}.jpg",
                    text_fr=f"Décrivez l'image {index}.",
                    word_fr=f"mot{index}",
                    sentence_fr=f"Phrase de l'image {index}.",
                    status=ContentStatus.PUBLISHED,
                )
            )
        s.add(
            m.Prompt(
                id=SOUSSOU_PROMPT,
                language_code="sus",
                kind=PromptKind.REPEAT,
                theme="salutations",
                audio_url="/media/prompts/sus/consigne.ogg",
                text_fr="Bonjour.",
                status=ContentStatus.PUBLISHED,
            )
        )
        s.add(m.Prompt(language_code="fuf", kind=PromptKind.ANSWER, theme="famille", status=ContentStatus.DRAFT))


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """Fournit un client HTTP branché sur l'application (quotas réinitialisés)."""
    from app.core.rate_limiting import rate_limiter
    from app.main import create_app

    rate_limiter.reset()
    application = create_app()
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as http:
        yield http


async def set_password(email: str, password: str = PASSWORD) -> None:
    """Donne un mot de passe à un compte créé par l'API (qui n'en a pas avant l'invitation)."""
    async with session_scope() as s:
        user = (await s.execute(select(m.User).where(m.User.email == email))).unique().scalar_one()
        user.hashed_password = hash_password(password)


async def _login(client: AsyncClient, email: str) -> dict[str, str]:
    """Connecte un compte de test et renvoie l'en-tête d'autorisation."""
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}


@pytest.fixture
async def admin_headers(client: AsyncClient, seeded: None) -> dict[str, str]:
    """En-têtes du super-administrateur."""
    return await _login(client, ADMIN_EMAIL)


@pytest.fixture
async def linguist_headers(client: AsyncClient, seeded: None) -> dict[str, str]:
    """En-têtes du linguiste."""
    return await _login(client, LINGUIST_EMAIL)


@pytest.fixture
async def analyst_headers(client: AsyncClient, seeded: None) -> dict[str, str]:
    """En-têtes de l'analyste."""
    return await _login(client, ANALYST_EMAIL)


@pytest.fixture
async def collaborator_headers(client: AsyncClient, seeded: None) -> dict[str, str]:
    """Headers of the collaborator (Collaborateur role)."""
    return await _login(client, COLLABORATOR_EMAIL)


# --- Application mobile -------------------------------------------------------------------------------------------
def make_wav(seconds: float = 1.5) -> bytes:
    """Fichier WAV valide (silence, 8 kHz mono 16 bits)."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\x00\x00" * int(8000 * seconds))
    return buffer.getvalue()


async def register_device(client: AsyncClient, language: str = "fuf", **profile: str) -> dict[str, str]:
    """Inscrit un téléphone et renvoie l'en-tête X-Device-Token."""
    payload = {"languageCode": language, "consent": {"accepted": True, "method": "bouton", "version": "2026-12"}}
    response = await client.post("/api/v1/contributors", json=payload | profile)
    assert response.status_code == 201, response.text
    return {"X-Device-Token": response.json()["deviceToken"]}


async def register_challenger(client: AsyncClient, language: str = "fuf", **profile: str) -> dict[str, str]:
    """Inscrit un téléphone déjà rattaché à un compte Challenger (sans passer par le code de confirmation)."""
    headers = await register_device(client, language, **profile)
    async with session_scope() as s:
        contributor = (
            await s.execute(
                select(m.Contributor).where(m.Contributor.token_hash == hash_device_token(headers["X-Device-Token"]))
            )
        ).scalar_one()
        account = m.Account(email=f"{uuid.uuid4().hex[:12]}@test.gn")
        s.add(account)
        await s.flush()
        contributor.account_id = account.id
    return headers


@pytest.fixture
async def device(client: AsyncClient, seeded: None) -> dict[str, str]:
    """Téléphone inscrit en Pular (femme, 25-34 ans, Moyenne-Guinée)."""
    return await register_device(client, ageRange="25_34", gender="femme", region="moyenne_guinee")
