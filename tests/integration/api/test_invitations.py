"""Tests des invitations : compte créé sans mot de passe, lien reçu par email, choix du mot de passe."""

import re
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

import app.database.models as m
from app.core.exceptions import IntegrationError
from app.database.base import utcnow
from app.database.session import session_scope
from tests.conftest import PASSWORD


USERS = "/api/v1/admin/users"
INVITATION = "/api/v1/auth/invitation"
ACCEPT = "/api/v1/auth/invitation/accept"
ACCOUNT = {"email": "Kadi@Test.gn", "fullName": "Kadiatou Diallo", "role": "Analyste"}
GOOD_PASSWORD = "NouveauMot2026!"


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Remplace l'envoi SMTP : chaque email « envoyé » est gardé dans cette liste."""
    sent: list[dict] = []

    async def fake_send(to: str, subject: str, body: str) -> None:
        sent.append({"to": to, "subject": subject, "body": body})

    monkeypatch.setattr("app.services.common.invitation_service.send_email", fake_send)
    return sent


def token_of(outbox: list[dict]) -> str:
    match = re.search(r"/invitation\?token=([\w-]+)", outbox[-1]["body"])
    assert match
    return match.group(1)


async def invite(client: AsyncClient, headers: dict) -> dict:
    response = await client.post(USERS, json=ACCOUNT, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_without_password_sends_invitation(
    client: AsyncClient, admin_headers: dict, outbox: list[dict]
) -> None:
    user = await invite(client, admin_headers)
    assert user["invitationPending"] is True and user["invitationEmailSent"] is True
    assert "password" not in user
    assert len(outbox) == 1 and outbox[0]["to"] == "kadi@test.gn"
    body = outbox[0]["body"]
    assert "Kadiatou Diallo" in body and "Analyste" in body and "72 heures" in body
    assert "http://localhost:4101/invitation?token=" in body
    listed = (await client.get(USERS, headers=admin_headers)).json()["items"]
    assert next(u for u in listed if u["email"] == "kadi@test.gn")["invitationPending"] is True
    assert next(u for u in listed if u["email"] == "admin@test.gn")["invitationPending"] is False


async def test_password_is_refused_in_create_payload(client: AsyncClient, admin_headers: dict) -> None:
    response = await client.post(USERS, json={**ACCOUNT, "password": PASSWORD}, headers=admin_headers)
    assert response.status_code == 422


async def test_login_before_accepting_gives_generic_error(
    client: AsyncClient, admin_headers: dict, outbox: list[dict]
) -> None:
    await invite(client, admin_headers)
    pending = await client.post("/api/v1/auth/login", json={"email": "kadi@test.gn", "password": PASSWORD})
    unknown = await client.post("/api/v1/auth/login", json={"email": "inconnu@test.gn", "password": PASSWORD})
    assert pending.status_code == unknown.status_code == 401
    assert pending.json()["error"]["message"] == unknown.json()["error"]["message"] == "Identifiants invalides."


async def test_get_invitation_valid_then_accept_logs_in(
    client: AsyncClient, admin_headers: dict, outbox: list[dict]
) -> None:
    await invite(client, admin_headers)
    token = token_of(outbox)
    info = await client.get(INVITATION, params={"token": token})
    assert info.status_code == 200 and info.json() == {"email": "kadi@test.gn", "fullName": "Kadiatou Diallo"}

    weak = await client.post(ACCEPT, json={"token": token, "password": "court"})
    assert weak.status_code == 422
    accepted = await client.post(ACCEPT, json={"token": token, "password": GOOD_PASSWORD})
    assert accepted.status_code == 200, accepted.text
    session = accepted.json()
    assert session["tokenType"] == "bearer" and session["accessToken"] and session["refreshToken"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {session['accessToken']}"})
    assert me.json()["email"] == "kadi@test.gn" and me.json()["invitationPending"] is False
    login = await client.post("/api/v1/auth/login", json={"email": "kadi@test.gn", "password": GOOD_PASSWORD})
    assert login.status_code == 200

    again = await client.post(ACCEPT, json={"token": token, "password": GOOD_PASSWORD})
    assert again.status_code == 404 and again.json()["error"]["code"] == "invitation_invalide"
    consumed = await client.get(INVITATION, params={"token": token})
    assert consumed.status_code == 404 and consumed.json()["error"]["code"] == "invitation_invalide"
    assert "n'est plus valable" in consumed.json()["error"]["message"]


async def test_unknown_and_expired_tokens_are_invalid(
    client: AsyncClient, admin_headers: dict, outbox: list[dict]
) -> None:
    unknown = await client.get(INVITATION, params={"token": "nimporte-quoi"})
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "invitation_invalide"
    await invite(client, admin_headers)
    token = token_of(outbox)
    async with session_scope() as s:
        invitation = (await s.execute(select(m.UserInvitation))).scalar_one()
        invitation.expires_at = utcnow() - timedelta(minutes=1)
    expired = await client.get(INVITATION, params={"token": token})
    assert expired.status_code == 404 and expired.json()["error"]["code"] == "invitation_invalide"
    assert (await client.post(ACCEPT, json={"token": token, "password": GOOD_PASSWORD})).status_code == 404
    async with session_scope() as s:
        invitation = (await s.execute(select(m.UserInvitation))).scalar_one()
        assert len(invitation.token_hash) == 64 and token not in invitation.token_hash


async def test_resend_invalidates_previous_link(client: AsyncClient, admin_headers: dict, outbox: list[dict]) -> None:
    user = await invite(client, admin_headers)
    first = token_of(outbox)
    resent = await client.post(f"{USERS}/{user['id']}/invitation", headers=admin_headers)
    assert resent.status_code == 200 and resent.json()["invitationEmailSent"] is True
    second = token_of(outbox)
    assert len(outbox) == 2 and first != second
    assert (await client.get(INVITATION, params={"token": first})).status_code == 404
    assert (await client.get(INVITATION, params={"token": second})).status_code == 200


async def test_resend_after_acceptance_is_refused(client: AsyncClient, admin_headers: dict, outbox: list[dict]) -> None:
    user = await invite(client, admin_headers)
    await client.post(ACCEPT, json={"token": token_of(outbox), "password": GOOD_PASSWORD})
    response = await client.post(f"{USERS}/{user['id']}/invitation", headers=admin_headers)
    assert response.status_code == 409


async def test_resend_requires_user_management_permission(
    client: AsyncClient, admin_headers: dict, linguist_headers: dict, outbox: list[dict]
) -> None:
    user = await invite(client, admin_headers)
    assert (await client.post(f"{USERS}/{user['id']}/invitation", headers=linguist_headers)).status_code == 403
    assert (await client.post(f"{USERS}/unknown/invitation", headers=admin_headers)).status_code == 404


async def test_email_failure_keeps_account_and_invitation(
    client: AsyncClient, admin_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def failing_send(to: str, subject: str, body: str) -> None:
        raise IntegrationError("down")

    monkeypatch.setattr("app.services.common.invitation_service.send_email", failing_send)
    user = await invite(client, admin_headers)
    assert user["invitationEmailSent"] is False and user["invitationPending"] is True
    async with session_scope() as s:
        assert len((await s.execute(select(m.UserInvitation))).scalars().all()) == 1


async def test_invitation_events_are_audited(client: AsyncClient, admin_headers: dict, outbox: list[dict]) -> None:
    await invite(client, admin_headers)
    await client.post(ACCEPT, json={"token": token_of(outbox), "password": GOOD_PASSWORD})
    entries = (await client.get("/api/v1/admin/audit-logs", params={"module": "Comptes"}, headers=admin_headers)).json()
    assert {e["details"].get("invitation") for e in entries["items"]} >= {"créée", "acceptée"}


async def test_public_invitation_endpoints_are_rate_limited(client: AsyncClient, db: None) -> None:
    codes = [(await client.get(INVITATION, params={"token": "x"})).status_code for _ in range(12)]
    assert codes[:10] == [404] * 10 and 429 in codes[10:]
