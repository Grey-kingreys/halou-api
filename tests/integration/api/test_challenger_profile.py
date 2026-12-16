"""Tests du profil complet d'un compte Challenger : nom, âge, genre, région."""

from httpx import AsyncClient

from tests.conftest import register_challenger, register_device
from tests.integration.api.test_challenger import ME, become_challenger, outbox  # noqa: F401


PROFILE_URL = f"{ME}/profile"
PROFILE = {"name": "  Mariama Diallo ", "ageRange": "35_49", "gender": "femme", "region": "basse_guinee"}


async def test_new_account_is_incomplete_then_complete_after_profile(
    client: AsyncClient,
    device: dict,
    outbox: list[dict],  # noqa: F811
) -> None:
    confirmed = await become_challenger(client, device, outbox, "mariama@kumakaan.gn")
    assert confirmed["joinedExistingAccount"] is False and confirmed["profileComplete"] is False
    me = (await client.get(ME, headers=device)).json()
    assert me["profileComplete"] is False and me["name"] is None

    saved = await client.put(PROFILE_URL, headers=device, json=PROFILE)
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["name"] == "Mariama Diallo" and body["profileComplete"] is True
    assert (body["ageRange"], body["gender"], body["region"]) == ("35_49", "femme", "basse_guinee")
    me = (await client.get(ME, headers=device)).json()
    assert me["name"] == "Mariama Diallo" and me["profileComplete"] is True and me["region"] == "basse_guinee"


async def test_invalid_profile_is_refused_in_french(client: AsyncClient, seeded: None) -> None:
    headers = await register_challenger(client)
    for bad in (
        {**PROFILE, "name": "   "},
        {**PROFILE, "name": "x" * 81},
        {**PROFILE, "ageRange": "12_17"},
        {**PROFILE, "gender": "autre"},
        {**PROFILE, "region": "mars"},
        {"name": "Awa"},
    ):
        response = await client.put(PROFILE_URL, headers=headers, json=bad)
        assert response.status_code == 422, bad
        assert response.json()["error"]["code"] == "donnees_invalides"


async def test_device_without_account_gets_compte_requis(client: AsyncClient, device: dict) -> None:
    response = await client.put(PROFILE_URL, headers=device, json=PROFILE)
    assert response.status_code == 403 and response.json()["error"]["code"] == "compte_requis"


async def test_second_device_joining_gets_the_demographics(
    client: AsyncClient,
    device: dict,
    outbox: list[dict],  # noqa: F811
) -> None:
    await become_challenger(client, device, outbox, "famille@kumakaan.gn")
    assert (await client.put(PROFILE_URL, headers=device, json=PROFILE)).status_code == 200

    second = await register_device(client)
    assert (await client.get(ME, headers=second)).json()["region"] is None
    joined = await become_challenger(client, second, outbox, "famille@kumakaan.gn")
    assert joined["joinedExistingAccount"] is True and joined["profileComplete"] is True
    contributor = joined["contributor"]
    assert (contributor["ageRange"], contributor["gender"], contributor["region"]) == (
        "35_49",
        "femme",
        "basse_guinee",
    )
    assert contributor["name"] == "Mariama Diallo"
