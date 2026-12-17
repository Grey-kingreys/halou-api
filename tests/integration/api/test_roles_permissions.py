"""Tests du gestionnaire des rôles et des permissions (super-administrateur)."""

from httpx import AsyncClient

from tests.conftest import PASSWORD, set_password


ROLES = "/api/v1/admin/roles"


async def roles_by_name(client: AsyncClient, headers: dict) -> dict[str, dict]:
    response = await client.get(ROLES, headers=headers)
    assert response.status_code == 200, response.text
    return {role["name"]: role for role in response.json()}


async def test_catalog_and_matrix_are_reserved_to_super_admin(
    client: AsyncClient, admin_headers: dict, linguist_headers: dict, analyst_headers: dict
) -> None:
    """GET /admin/permissions et /admin/roles : 200 pour le super-admin, 403 pour les autres."""
    for headers in (linguist_headers, analyst_headers):
        assert (await client.get("/api/v1/admin/permissions", headers=headers)).status_code == 403
        assert (await client.get(ROLES, headers=headers)).status_code == 403
    catalog = (await client.get("/api/v1/admin/permissions", headers=admin_headers)).json()
    by_code = {p["code"]: p for p in catalog}
    assert by_code["users:manage"]["reserved"] is True
    assert by_code["dataset:export"]["sensitive"] is True
    assert by_code["dataset:export"]["group"] == "Voix collectées"
    assert by_code["prompts:publish"]["sensitive"] is False


async def test_roles_list_shows_effective_and_default_permissions(client: AsyncClient, admin_headers: dict) -> None:
    """Les rôles prévus d'abord, avec permissions, valeurs par défaut et nombre de comptes."""
    response = await client.get(ROLES, headers=admin_headers)
    names = [r["name"] for r in response.json()]
    assert names == ["Super-administrateur", "Linguiste", "Analyste", "Collaborateur"]
    roles = {r["name"]: r for r in response.json()}
    admin, editor = roles["Super-administrateur"], roles["Linguiste"]
    assert admin["isLocked"] is True and "users:manage" in admin["permissions"]
    assert editor["isSystem"] is True and editor["isLocked"] is False
    assert editor["permissions"] == editor["defaultPermissions"]
    assert "dataset:export" not in editor["permissions"]
    assert editor["usersCount"] == 1


async def test_changing_a_role_applies_at_once_and_is_audited(
    client: AsyncClient, admin_headers: dict, linguist_headers: dict
) -> None:
    """Retirer prompts:publish à l'Linguiste : /auth/me change à la requête suivante, sans reconnexion ; journal en Avertissement."""
    editor = (await roles_by_name(client, admin_headers))["Linguiste"]
    wanted = [p for p in editor["permissions"] if p != "prompts:publish"] + ["audit:read"]
    response = await client.patch(f"{ROLES}/{editor['id']}", json={"permissions": wanted}, headers=admin_headers)
    assert response.status_code == 200, response.text
    assert "prompts:publish" not in response.json()["permissions"]
    me = (await client.get("/api/v1/auth/me", headers=linguist_headers)).json()
    assert "prompts:publish" not in me["permissions"] and "audit:read" in me["permissions"]
    assert (await client.get("/api/v1/admin/audit-logs", headers=linguist_headers)).status_code == 200
    logs = (await client.get("/api/v1/admin/audit-logs", params={"module": "Rôles"}, headers=admin_headers)).json()
    entry = logs["items"][0]
    assert (entry["action"], entry["resource"], entry["level"]) == ("Modification", "Linguiste", "Avertissement")


async def test_reset_restores_default_permissions(client: AsyncClient, admin_headers: dict) -> None:
    """POST /roles/{id}/reset : retour aux permissions par défaut ; refusé pour un rôle personnalisé."""
    manager = (await roles_by_name(client, admin_headers))["Analyste"]
    await client.patch(f"{ROLES}/{manager['id']}", json={"permissions": ["dashboard:read"]}, headers=admin_headers)
    reset = await client.post(f"{ROLES}/{manager['id']}/reset", headers=admin_headers)
    assert reset.status_code == 200
    assert reset.json()["permissions"] == manager["defaultPermissions"]
    custom = await client.post(ROLES, json={"name": "Bénévole"}, headers=admin_headers)
    assert (await client.post(f"{ROLES}/{custom.json()['id']}/reset", headers=admin_headers)).status_code == 422


async def test_super_admin_role_is_locked(client: AsyncClient, admin_headers: dict) -> None:
    """Impossible de retirer une permission au Super-administrateur, de le renommer ou de le supprimer."""
    admin = (await roles_by_name(client, admin_headers))["Super-administrateur"]
    url = f"{ROLES}/{admin['id']}"
    assert (await client.patch(url, json={"permissions": []}, headers=admin_headers)).status_code == 422
    assert (await client.patch(url, json={"name": "Chef"}, headers=admin_headers)).status_code == 422
    assert (await client.delete(url, headers=admin_headers)).status_code == 422
    assert (await client.get("/api/v1/admin/users", headers=admin_headers)).status_code == 200


async def test_reserved_and_unknown_permissions_are_refused(client: AsyncClient, admin_headers: dict) -> None:
    """users:manage ne se donne à aucun autre rôle (422) ; une permission inconnue est refusée (422)."""
    editor = (await roles_by_name(client, admin_headers))["Linguiste"]
    reserved = await client.patch(
        f"{ROLES}/{editor['id']}", json={"permissions": ["users:manage"]}, headers=admin_headers
    )
    assert reserved.status_code == 422
    assert "permissions" in reserved.json()["error"]["details"]["fields"]
    unknown = await client.post(ROLES, json={"name": "Pirate", "permissions": ["root:all"]}, headers=admin_headers)
    assert unknown.status_code == 422
    assert (
        await client.patch(f"{ROLES}/{editor['id']}", json={"permissions": None}, headers=admin_headers)
    ).status_code == 422


async def test_custom_role_lifecycle(client: AsyncClient, admin_headers: dict) -> None:
    """Créer un rôle, lui attribuer un compte qui n'a que ses permissions, puis le supprimer une fois libéré."""
    created = await client.post(
        ROLES,
        json={
            "name": "  Communication ",
            "description": "<b>Réseaux sociaux</b>",
            "permissions": ["prompts:write", "prompts:read"],
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    role = created.json()
    assert (role["name"], role["description"], role["isSystem"]) == ("Communication", "Réseaux sociaux", False)
    assert role["permissions"] == ["prompts:read", "prompts:write"] and role["defaultPermissions"] == []

    account = {"email": "com@test.gn", "fullName": "Kadiatou Diallo", "role": "Communication"}
    user = await client.post("/api/v1/admin/users", json=account, headers=admin_headers)
    assert user.status_code == 201, user.text
    await set_password("com@test.gn")
    login = await client.post("/api/v1/auth/login", json={"email": "com@test.gn", "password": PASSWORD})
    me = (
        await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {login.json()['accessToken']}"})
    ).json()
    assert me["role"] == "Communication" and sorted(me["permissions"]) == ["prompts:read", "prompts:write"]

    busy = await client.delete(f"{ROLES}/{role['id']}", headers=admin_headers)
    assert busy.status_code == 409 and busy.json()["error"]["details"]["usersCount"] == 1
    await client.patch(f"/api/v1/admin/users/{user.json()['id']}", json={"role": "Linguiste"}, headers=admin_headers)
    assert (await client.delete(f"{ROLES}/{role['id']}", headers=admin_headers)).status_code == 204
    assert "Communication" not in await roles_by_name(client, admin_headers)


async def test_role_names_are_unique_and_system_names_fixed(client: AsyncClient, admin_headers: dict) -> None:
    """Nom déjà pris (casse ignorée, accents compris) → 409 ; rôles prévus ni renommés ni supprimés → 422."""
    assert (await client.post(ROLES, json={"name": "linguiste"}, headers=admin_headers)).status_code == 409
    first = (await client.post(ROLES, json={"name": "Bénévole"}, headers=admin_headers)).json()
    second = (await client.post(ROLES, json={"name": "Stagiaire"}, headers=admin_headers)).json()
    clash = await client.patch(f"{ROLES}/{second['id']}", json={"name": "BÉNÉVOLE"}, headers=admin_headers)
    assert clash.status_code == 409
    renamed = await client.patch(f"{ROLES}/{first['id']}", json={"name": "Bénévoles"}, headers=admin_headers)
    assert renamed.json()["name"] == "Bénévoles"
    editor = (await roles_by_name(client, admin_headers))["Linguiste"]
    assert (
        await client.patch(f"{ROLES}/{editor['id']}", json={"name": "Rédacteur"}, headers=admin_headers)
    ).status_code == 422
    assert (await client.delete(f"{ROLES}/{editor['id']}", headers=admin_headers)).status_code == 422
    same = await client.patch(
        f"{ROLES}/{editor['id']}", json={"name": "Linguiste", "description": "Contenus"}, headers=admin_headers
    )
    assert same.status_code == 200 and same.json()["description"] == "Contenus"


async def test_unknown_role_is_404(client: AsyncClient, admin_headers: dict) -> None:
    """Rôle inexistant → 404 au format d'erreur commun."""
    assert (await client.get(f"{ROLES}/9999", headers=admin_headers)).status_code == 404
