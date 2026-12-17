"""Tests du mode Challenger : codes de confirmation, rattachement, points en attente puis confirmés, série de jours."""

import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

import app.database.models as m
from app.core.config import settings
from app.database.session import session_scope
from tests.conftest import make_wav, register_challenger, register_device


ME = "/api/v1/me"
CODE_URL = f"{ME}/challenger/code"
CONFIRM_URL = f"{ME}/challenger/confirm"
PROMPT = "00000000-0000-4000-8000-000000000000"


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Remplace l'envoi SMTP : chaque email « envoyé » est gardé dans cette liste."""
    sent: list[dict] = []

    async def fake_send(to: str, subject: str, body: str) -> None:
        sent.append({"to": to, "subject": subject, "body": body})

    monkeypatch.setattr("app.services.collection.challenger_service.send_email", fake_send)
    return sent


def last_code(outbox: list[dict]) -> str:
    match = re.search(r"\b(\d{6})\b", outbox[-1]["body"])
    assert match
    return match.group(1)


async def become_challenger(client: AsyncClient, headers: dict, outbox: list[dict], email: str) -> dict:
    """Demande puis confirme un code par email ; renvoie la réponse JSON de la confirmation."""
    assert (await client.post(CODE_URL, headers=headers, json={"email": email})).status_code == 202
    response = await client.post(CONFIRM_URL, headers=headers, json={"email": email, "code": last_code(outbox)})
    assert response.status_code == 200, response.text
    return response.json()


async def send_voice(client: AsyncClient, headers: dict) -> str:
    recording_id = str(uuid.uuid4())
    response = await client.post(
        "/api/v1/recordings",
        headers=headers,
        data={
            "id": recording_id,
            "durationMs": "1500",
            "recordedAt": datetime.now(UTC).isoformat(),
            "promptId": PROMPT,
        },
        files={"file": ("voix.wav", make_wav(), "audio/wav")},
    )
    assert response.status_code == 201, response.text
    return recording_id


async def vote_yes(client: AsyncClient, headers: dict, recording_id: str) -> None:
    batch = {"items": [{"id": str(uuid.uuid4()), "recordingId": recording_id, "vote": "oui"}]}
    response = await client.post("/api/v1/validations", headers=headers, json=batch)
    assert response.json()["items"][0]["result"] == "accepte"


async def points(client: AsyncClient, headers: dict) -> dict:
    response = await client.get(f"{ME}/points", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# ------------------------------------------------------------------------------ codes
async def test_email_code_is_sent_and_confirmation_switches_to_challenger(
    client: AsyncClient, device: dict, outbox: list[dict]
) -> None:
    assert (await client.get(ME, headers=device)).json()["mode"] == "simple"

    requested = await client.post(CODE_URL, headers=device, json={"email": "Amadou@Kumakaan.gn"})
    assert requested.status_code == 202
    body = requested.json()
    assert body["channel"] == "email" and body["targetMasked"] == "a***@kumakaan.gn"
    assert body["expiresInSeconds"] == 600 and body["devCode"] is None
    assert outbox[0]["to"] == "amadou@kumakaan.gn" and "Koumakaan" in outbox[0]["subject"]

    confirmed = await client.post(
        CONFIRM_URL, headers=device, json={"email": "amadou@kumakaan.gn", "code": last_code(outbox)}
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["joinedExistingAccount"] is False
    me = (await client.get(ME, headers=device)).json()
    assert me["mode"] == "challenger" and me["emailMasked"] == "a***@kumakaan.gn" and me["phoneMasked"] is None


async def test_wrong_code_counts_attempts_then_locks_the_code(
    client: AsyncClient, device: dict, outbox: list[dict]
) -> None:
    await client.post(CODE_URL, headers=device, json={"email": "fatou@kumakaan.gn"})
    good = last_code(outbox)
    bad = "000000" if good != "000000" else "111111"

    first = await client.post(CONFIRM_URL, headers=device, json={"email": "fatou@kumakaan.gn", "code": bad})
    assert first.status_code == 422 and first.json()["error"]["code"] == "code_invalide"
    assert first.json()["error"]["details"]["remainingAttempts"] == settings.CHALLENGER_CODE_MAX_ATTEMPTS - 1
    assert (await client.get(ME, headers=device)).json()["mode"] == "simple"

    for _ in range(settings.CHALLENGER_CODE_MAX_ATTEMPTS - 1):
        await client.post(CONFIRM_URL, headers=device, json={"email": "fatou@kumakaan.gn", "code": bad})
    locked = await client.post(CONFIRM_URL, headers=device, json={"email": "fatou@kumakaan.gn", "code": good})
    assert locked.status_code == 429 and locked.json()["error"]["code"] == "trop_d_essais"

    # Un nouveau code remplace le précédent : l'ancien ne marche plus, le nouveau oui
    await client.post(CODE_URL, headers=device, json={"email": "fatou@kumakaan.gn"})
    fresh = last_code(outbox)
    ok = await client.post(CONFIRM_URL, headers=device, json={"email": "fatou@kumakaan.gn", "code": fresh})
    assert ok.status_code == 200


async def test_confirmation_without_request_or_with_other_target_is_refused(
    client: AsyncClient, device: dict, outbox: list[dict]
) -> None:
    nothing = await client.post(CONFIRM_URL, headers=device, json={"email": "x@kumakaan.gn", "code": "123456"})
    assert nothing.status_code == 422 and nothing.json()["error"]["code"] == "code_invalide"
    await client.post(CODE_URL, headers=device, json={"email": "a@kumakaan.gn"})
    other = await client.post(CONFIRM_URL, headers=device, json={"email": "b@kumakaan.gn", "code": last_code(outbox)})
    assert other.status_code == 422 and other.json()["error"]["code"] == "code_invalide"


async def test_expired_code_is_refused(
    client: AsyncClient, device: dict, outbox: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "CHALLENGER_CODE_TTL_MINUTES", -1)  # déjà périmé à la création
    await client.post(CODE_URL, headers=device, json={"email": "old@kumakaan.gn"})
    response = await client.post(
        CONFIRM_URL, headers=device, json={"email": "old@kumakaan.gn", "code": last_code(outbox)}
    )
    assert response.status_code == 422 and response.json()["error"]["code"] == "code_expire"


async def test_code_is_stored_hashed(client: AsyncClient, device: dict, outbox: list[dict]) -> None:
    from sqlalchemy import select

    await client.post(CODE_URL, headers=device, json={"email": "hash@kumakaan.gn"})
    async with session_scope() as session:
        stored = (await session.execute(select(m.VerificationCode))).scalar_one()
    assert last_code(outbox) not in stored.code_hash and len(stored.code_hash) == 64


async def test_sms_is_simulated_and_code_is_returned_only_in_development(
    client: AsyncClient, device: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    hidden = await client.post(CODE_URL, headers=device, json={"phone": "620 00 00 01"})
    assert hidden.status_code == 202 and hidden.json()["devCode"] is None
    assert hidden.json()["channel"] == "sms" and hidden.json()["targetMasked"] == "+224*******01"

    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    shown = await client.post(CODE_URL, headers=device, json={"phone": "620 00 00 01"})
    code = shown.json()["devCode"]
    assert re.fullmatch(r"\d{6}", code)
    confirmed = await client.post(CONFIRM_URL, headers=device, json={"phone": "+224620000001", "code": code})
    assert confirmed.status_code == 200 and confirmed.json()["contributor"]["phoneMasked"] == "+224*******01"

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    refused = await client.post(CODE_URL, headers=await register_device(client), json={"phone": "620 00 00 02"})
    assert refused.status_code == 502


async def test_target_must_be_a_phone_or_an_email_not_both(client: AsyncClient, device: dict) -> None:
    both = await client.post(CODE_URL, headers=device, json={"phone": "620000000", "email": "a@kumakaan.gn"})
    neither = await client.post(CODE_URL, headers=device, json={})
    bad_phone = await client.post(CODE_URL, headers=device, json={"phone": "12"})
    assert both.status_code == 422 and neither.status_code == 422 and bad_phone.status_code == 422
    assert (await client.post(CODE_URL, json={"email": "a@kumakaan.gn"})).status_code == 401


async def test_codes_per_contact_are_limited(client: AsyncClient, device: dict, outbox: list[dict]) -> None:
    for _ in range(settings.CHALLENGER_CODES_PER_TARGET_PER_HOUR):
        assert (await client.post(CODE_URL, headers=device, json={"email": "spam@kumakaan.gn"})).status_code == 202
    other_phone = await register_device(client)
    blocked = await client.post(CODE_URL, headers=other_phone, json={"email": "spam@kumakaan.gn"})
    assert blocked.status_code == 429 and len(outbox) == settings.CHALLENGER_CODES_PER_TARGET_PER_HOUR


# ------------------------------------------------------------------------- rattachement
async def test_second_phone_joins_the_account_of_the_same_email_and_keeps_its_contributions(
    client: AsyncClient, device: dict, outbox: list[dict]
) -> None:
    first = await become_challenger(client, device, outbox, "famille@kumakaan.gn")
    second_phone = await register_device(client)
    await send_voice(client, device)
    await send_voice(client, second_phone)

    joined = await become_challenger(client, second_phone, outbox, "famille@kumakaan.gn")
    assert joined["joinedExistingAccount"] is True
    assert joined["contributor"]["id"] != first["contributor"]["id"]
    # Chaque téléphone garde ses voix
    assert (await client.get(f"{ME}/stats", headers=device)).json()["recordings"] == 1
    assert (await client.get(f"{ME}/stats", headers=second_phone)).json()["recordings"] == 1
    # Un seul compte pour les deux
    async with session_scope() as session:
        from sqlalchemy import func, select

        assert (await session.execute(select(func.count()).select_from(m.Account))).scalar_one() == 1


async def test_one_account_per_contact_refuses_mixing_accounts(
    client: AsyncClient, device: dict, outbox: list[dict]
) -> None:
    other = await register_device(client)
    await become_challenger(client, device, outbox, "un@kumakaan.gn")
    await become_challenger(client, other, outbox, "deux@kumakaan.gn")

    # Le téléphone « other » a son compte : il ne peut pas prendre l'email d'un autre compte
    await client.post(CODE_URL, headers=other, json={"email": "un@kumakaan.gn"})
    taken = await client.post(CONFIRM_URL, headers=other, json={"email": "un@kumakaan.gn", "code": last_code(outbox)})
    assert taken.status_code == 409
    # ni changer d'email
    await client.post(CODE_URL, headers=other, json={"email": "trois@kumakaan.gn"})
    changed = await client.post(
        CONFIRM_URL, headers=other, json={"email": "trois@kumakaan.gn", "code": last_code(outbox)}
    )
    assert changed.status_code == 409


async def test_account_can_add_a_phone_number_after_an_email(
    client: AsyncClient, device: dict, outbox: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    await become_challenger(client, device, outbox, "complet@kumakaan.gn")
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    code = (await client.post(CODE_URL, headers=device, json={"phone": "620000009"})).json()["devCode"]
    response = await client.post(CONFIRM_URL, headers=device, json={"phone": "620000009", "code": code})
    assert response.status_code == 200 and response.json()["joinedExistingAccount"] is False
    me = (await client.get(ME, headers=device)).json()
    assert me["emailMasked"] and me["phoneMasked"]


async def test_withdrawal_erases_the_contact_when_no_phone_remains(
    client: AsyncClient, device: dict, outbox: list[dict]
) -> None:
    await become_challenger(client, device, outbox, "partir@kumakaan.gn")
    assert (await client.delete(ME, headers=device)).status_code == 204
    async with session_scope() as session:
        from sqlalchemy import func, select

        assert (await session.execute(select(func.count()).select_from(m.Account))).scalar_one() == 0
        assert (await session.execute(select(func.count()).select_from(m.VerificationCode))).scalar_one() == 0


# ------------------------------------------------------------------------------ points
async def test_points_are_credited_only_at_validation_pending_then_confirmed(
    client: AsyncClient, device: dict, outbox: list[dict]
) -> None:
    recording_id = await send_voice(client, device)
    assert await points(client, device) == {
        "confirmedPoints": 0,
        "pendingPoints": 10,  # a voice waiting for its decision is 10 points that may come
        "streakDays": 1,
        "streakBonusPoints": 0,
        "contributedToday": True,
    }

    listeners = [await register_challenger(client) for _ in range(3)]
    for listener in listeners[:2]:
        await vote_yes(client, listener, recording_id)
    # 2 avis ne valident pas : rien n'est crédité, les points possibles restent en attente
    assert (await points(client, device))["pendingPoints"] == 10
    assert (await points(client, listeners[0])) | {"streakDays": 0} == {
        "confirmedPoints": 0,
        "pendingPoints": 2,
        "streakDays": 0,
        "streakBonusPoints": 0,
        "contributedToday": True,
    }

    await vote_yes(client, listeners[2], recording_id)  # 3e avis : la voix est validée
    author = await points(client, device)
    assert author["pendingPoints"] == 10 and author["confirmedPoints"] == 0
    for listener in listeners:
        assert (await points(client, listener))["confirmedPoints"] == 2

    await become_challenger(client, device, outbox, "points@kumakaan.gn")
    author = await points(client, device)
    assert author["confirmedPoints"] == 10 and author["pendingPoints"] == 0
    assert (await points(client, listeners[0]))["confirmedPoints"] == 2  # le compte du juge garde ses points


async def test_validating_twice_never_credits_twice(
    client: AsyncClient, device: dict, admin_headers: dict, outbox: list[dict]
) -> None:
    recording_id = await send_voice(client, device)
    for _ in range(3):
        await vote_yes(client, await register_challenger(client), recording_id)
    await client.patch(f"/api/v1/admin/recordings/{recording_id}", headers=admin_headers, json={"status": "en_attente"})
    again = await client.patch(
        f"/api/v1/admin/recordings/{recording_id}", headers=admin_headers, json={"status": "valide"}
    )
    assert again.status_code == 200
    assert (await points(client, device))["pendingPoints"] == 10


async def test_linguist_validation_credits_the_author(client: AsyncClient, device: dict, admin_headers: dict) -> None:
    recording_id = await send_voice(client, device)
    done = await client.patch(
        f"/api/v1/admin/recordings/{recording_id}", headers=admin_headers, json={"status": "valide"}
    )
    assert done.status_code == 200
    assert (await points(client, device))["pendingPoints"] == 10


async def test_account_points_add_up_across_phones(client: AsyncClient, device: dict, outbox: list[dict]) -> None:
    second = await register_device(client)
    for headers in (device, second):
        recording_id = await send_voice(client, headers)
        for _ in range(3):
            await vote_yes(client, await register_challenger(client), recording_id)
    await become_challenger(client, device, outbox, "somme@kumakaan.gn")
    assert (await points(client, device))["confirmedPoints"] == 10
    await become_challenger(client, second, outbox, "somme@kumakaan.gn")
    assert (await points(client, device))["confirmedPoints"] == 20
    assert (await points(client, second))["confirmedPoints"] == 20


async def test_streak_counts_consecutive_days_and_survives_until_the_end_of_tomorrow(
    client: AsyncClient, device: dict
) -> None:
    contributor_id = (await client.get(ME, headers=device)).json()["id"]
    now = datetime.now(UTC)

    async def add_voice_days_ago(days: int) -> None:
        async with session_scope() as session:
            session.add(
                m.Recording(
                    id=str(uuid.uuid4()),
                    contributor_id=contributor_id,
                    language_code="fuf",
                    mime_type="audio/wav",
                    size_bytes=1,
                    duration_ms=1500,
                    checksum_sha256="0" * 64,
                    recorded_at=now - timedelta(days=days),
                    received_at=now - timedelta(days=days),
                )
            )

    await add_voice_days_ago(1)
    await add_voice_days_ago(2)
    await add_voice_days_ago(4)  # trou : n'entre pas dans la série
    yesterday_only = await points(client, device)
    assert yesterday_only["streakDays"] == 2 and yesterday_only["contributedToday"] is False

    await send_voice(client, device)  # aujourd'hui : la série passe à 3
    streak = await points(client, device)
    assert streak["streakDays"] == 3 and streak["contributedToday"] is True
    assert streak["streakBonusPoints"] == 2  # 1 point par jour à partir du deuxième


async def test_a_no_vote_is_never_shown_as_pending_points(client: AsyncClient, device: dict) -> None:
    recording_id = await send_voice(client, device)
    listener = await register_challenger(client)
    batch = {"items": [{"id": str(uuid.uuid4()), "recordingId": recording_id, "vote": "non"}]}
    response = await client.post("/api/v1/validations", headers=listener, json=batch)
    assert response.json()["items"][0]["result"] == "accepte"
    # A "non" voter never earns points for this voice: nothing is announced as pending.
    assert (await points(client, listener))["pendingPoints"] == 0
