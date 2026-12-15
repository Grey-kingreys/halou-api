"""Tests de la gestion des comptes et du journal d'audit."""

from httpx import AsyncClient


async def test_only_super_admin_manages_accounts(
    client: AsyncClient, admin_headers: dict, linguist_headers: dict
) -> None:
    assert (await client.get("/api/v1/admin/users", headers=linguist_headers)).status_code == 403
    payload = {"email": "Mande@Test.gn", "fullName": "Mande", "role": "Collaborateur", "password": "Solide!Mot2026"}
    created = await client.post("/api/v1/admin/users", json=payload, headers=admin_headers)
    assert created.status_code == 201, created.text
    assert created.json()["email"] == "mande@test.gn"
    duplicate = await client.post("/api/v1/admin/users", json=payload, headers=admin_headers)
    assert duplicate.status_code == 409


async def test_actions_are_traced_in_audit_log(client: AsyncClient, admin_headers: dict) -> None:
    response = await client.get("/api/v1/admin/audit-logs", params={"module": "Sécurité"}, headers=admin_headers)
    assert response.status_code == 200
    entries = response.json()["items"]
    assert any(e["action"] == "Connexion" and e["result"] == "Succès" for e in entries)


async def test_unknown_role_is_rejected(client: AsyncClient, admin_headers: dict) -> None:
    payload = {"email": "x@test.gn", "fullName": "X Y", "role": "Pirate", "password": "Solide!Mot2026"}
    response = await client.post("/api/v1/admin/users", json=payload, headers=admin_headers)
    assert response.status_code == 422
