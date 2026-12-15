"""Tests de la connexion, du verrouillage, des jetons et du profil."""

from datetime import UTC, datetime, timedelta

from httpx import AsyncClient

from app.database.repositories.common.user_repository import UserRepository
from app.database.session import session_scope
from tests.conftest import ADMIN_EMAIL, LINGUIST_EMAIL, PASSWORD


async def test_login_then_me_returns_role_and_permissions(client: AsyncClient, linguist_headers: dict) -> None:
    response = await client.get("/api/v1/auth/me", headers=linguist_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == LINGUIST_EMAIL
    assert body["role"] == "Linguiste"
    assert "prompts:publish" in body["permissions"]
    assert "dataset:export" not in body["permissions"]


async def test_wrong_password_is_generic_401(client: AsyncClient, seeded: None) -> None:
    response = await client.post("/api/v1/auth/login", json={"email": LINGUIST_EMAIL, "password": "mauvais"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentification_requise"
    unknown = await client.post("/api/v1/auth/login", json={"email": "inconnu@test.gn", "password": "mauvais"})
    assert unknown.json()["error"]["message"] == response.json()["error"]["message"]


async def test_account_locks_after_five_failures(client: AsyncClient, seeded: None) -> None:
    for _ in range(5):
        await client.post("/api/v1/auth/login", json={"email": LINGUIST_EMAIL, "password": "mauvais"})
    locked = await client.post("/api/v1/auth/login", json={"email": LINGUIST_EMAIL, "password": PASSWORD})
    assert locked.status_code == 423
    assert locked.json()["error"]["code"] == "compte_verrouille"


async def test_refresh_token_issues_new_access_token(client: AsyncClient, seeded: None) -> None:
    tokens = (await client.post("/api/v1/auth/login", json={"email": LINGUIST_EMAIL, "password": PASSWORD})).json()
    refreshed = await client.post("/api/v1/auth/refresh", json={"refreshToken": tokens["refreshToken"]})
    assert refreshed.status_code == 200
    # Un jeton d'accès ne vaut pas jeton de rafraîchissement
    wrong = await client.post("/api/v1/auth/refresh", json={"refreshToken": tokens["accessToken"]})
    assert wrong.status_code == 401


async def test_admin_route_without_token_is_401(client: AsyncClient, seeded: None) -> None:
    response = await client.get("/api/v1/admin/prompts")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentification_requise"


async def test_change_password_rejects_weak_password(client: AsyncClient, linguist_headers: dict) -> None:
    response = await client.post(
        "/api/v1/auth/change-password",
        json={"currentPassword": PASSWORD, "newPassword": "court"},
        headers=linguist_headers,
    )
    assert response.status_code == 422


async def test_login_form_returns_oauth2_field_names(client: AsyncClient, seeded: None) -> None:
    """Le bouton Authorize de Swagger attend access_token : la variante formulaire reste en snake_case."""
    response = await client.post("/api/v1/auth/login/form", data={"username": ADMIN_EMAIL, "password": PASSWORD})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200


async def test_old_failures_are_forgotten(client: AsyncClient, seeded: None) -> None:
    """Quatre échecs anciens + un échec aujourd'hui ne verrouillent pas le compte."""
    async with session_scope() as s:
        user = await UserRepository(s).get_by_email(LINGUIST_EMAIL)
        assert user is not None
        user.failed_login_count = 4
        user.last_failed_login_at = datetime.now(UTC) - timedelta(days=3)
    await client.post("/api/v1/auth/login", json={"email": LINGUIST_EMAIL, "password": "mauvais"})
    ok = await client.post("/api/v1/auth/login", json={"email": LINGUIST_EMAIL, "password": PASSWORD})
    assert ok.status_code == 200
