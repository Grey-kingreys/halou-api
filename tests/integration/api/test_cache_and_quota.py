"""Tests of the cache headers, audio types, gzip exclusion and per-device quota."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import Response
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request

from app.core import rate_limiting
from app.core.config import Settings, settings
from app.core.constants import RoleName
from app.core.middleware import GZIP_EXCLUDED_CONTENT_TYPES, GlobalRateLimitMiddleware, register_middlewares
from app.core.permissions import ROLE_PERMISSIONS, Permission
from app.core.rate_limiting import PUBLIC_IP_LIMIT_PER_MINUTE, global_quota_checks, rate_limiter
from app.core.storage import AUDIO_MIME_BY_EXTENSION, sniff_audio
from app.main import CrossOriginStaticFiles, create_app
from tests.conftest import make_wav, register_challenger, register_device


PROMPT = "00000000-0000-4000-8000-000000000000"
API = settings.API_V1_PREFIX
PHONE_IP = "10.0.0.1"  # every phone of these tests shares this operator address
MEDIA_FILE = "t15/quota-3fa9c1.ogg"


def _write_media(name: str, content: bytes = b"OggS" + b"\x00" * 2000) -> None:
    target = settings.MEDIA_ROOT / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


# ---------------------------------------------------------------------------
# Audio types: every format storage accepts has an explicit audio type
# ---------------------------------------------------------------------------
# First bytes of each format sniff_audio recognizes
AUDIO_HEADS = [
    b"RIFF\x00\x00\x00\x00WAVEfmt ",
    b"OggS" + b"\x00" * 12,
    b"\x1aE\xdf\xa3" + b"\x00" * 12,
    b"fLaC" + b"\x00" * 12,
    b"#!AMR\n" + b"\x00" * 10,
    b"\x00\x00\x00\x18ftyp3gp4\x00\x00\x00\x00",
    b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00",
    b"ID3" + b"\x00" * 13,
    b"\xff\xfb" + b"\x00" * 14,
]


@pytest.mark.parametrize("head", AUDIO_HEADS)
def test_every_accepted_audio_format_has_its_explicit_type(head: bytes) -> None:
    sniffed = sniff_audio(head)
    assert sniffed is not None
    mime, extension = sniffed
    assert AUDIO_MIME_BY_EXTENSION[f".{extension}"] == mime


# ---------------------------------------------------------------------------
# /media: cache and types
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("name", "mime"),
    [
        ("t15/voix-3fa9c1.ogg", "audio/ogg"),
        ("t15/voix-3fa9c1.mp3", "audio/mpeg"),
        ("t15/voix-3fa9c1.webm", "audio/webm"),
        ("t15/voix-3fa9c1.m4a", "audio/mp4"),
        ("t15/voix-3fa9c1.wav", "audio/wav"),
        ("t15/voix-3fa9c1.opus", "audio/ogg"),
        ("t15/voix-3fa9c1.flac", "audio/flac"),
        ("t15/voix-3fa9c1.amr", "audio/amr"),
        ("t15/voix-3fa9c1.3gp", "audio/3gpp"),
    ],
)
async def test_versioned_media_is_immutable_with_an_audio_type(client: AsyncClient, name: str, mime: str) -> None:
    _write_media(name)
    response = await client.get(f"/media/{name}", headers={"Accept-Encoding": "gzip"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert response.headers["content-type"] == mime  # no charset: never served as text
    assert "content-encoding" not in response.headers
    assert response.headers["etag"]
    assert response.headers["cross-origin-resource-policy"] == "cross-origin"


async def test_media_with_a_plain_name_is_cached_one_day_with_etag(client: AsyncClient) -> None:
    _write_media("t15/consigne.ogg")
    response = await client.get("/media/t15/consigne.ogg")
    assert response.headers["cache-control"] == "public, max-age=86400"
    assert response.headers["etag"]
    revalidated = await client.get("/media/t15/consigne.ogg", headers={"If-None-Match": response.headers["etag"]})
    assert revalidated.status_code == 304


async def test_missing_media_is_not_cached(client: AsyncClient) -> None:
    response = await client.get("/media/t15/absent-3fa9c1.ogg")
    assert response.status_code == 404
    assert "cache-control" not in response.headers


# ---------------------------------------------------------------------------
# Voice audio: private cache, audio type, no gzip, errors never cached
# ---------------------------------------------------------------------------
async def _send_voice(client: AsyncClient, headers: dict) -> str:
    recording_id = str(uuid.uuid4())
    response = await client.post(
        f"{API}/recordings",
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


async def test_voice_audio_is_private_cached_typed_and_not_compressed(
    client: AsyncClient, device: dict, admin_headers: dict
) -> None:
    recording_id = await _send_voice(client, device)
    owner = await client.get(f"{API}/recordings/{recording_id}/audio", headers=device | {"Accept-Encoding": "gzip"})
    admin = await client.get(
        f"{API}/admin/recordings/{recording_id}/audio", headers=admin_headers | {"Accept-Encoding": "gzip"}
    )
    for response in (owner, admin):
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, max-age=86400"
        assert response.headers["content-type"] == "audio/wav"
        assert "content-encoding" not in response.headers
        assert response.headers["etag"]


async def test_voice_audio_errors_are_never_cached(
    client: AsyncClient, device: dict, admin_headers: dict, analyst_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    recording_id = await _send_voice(client, device)
    unknown = str(uuid.uuid4())
    other_phone = await register_device(client)  # no account: may not listen to other people's voices
    analyst_without_listening = set(ROLE_PERMISSIONS[RoleName.ANALYST]) - {Permission.RECORDINGS_READ}
    monkeypatch.setitem(ROLE_PERMISSIONS, RoleName.ANALYST, analyst_without_listening)
    cases = [
        (f"{API}/recordings/{recording_id}/audio", {}, 401),
        (f"{API}/recordings/{unknown}/audio", device, 404),
        (f"{API}/recordings/{recording_id}/audio", other_phone, 403),
        (f"{API}/admin/recordings/{recording_id}/audio", {}, 401),
        (f"{API}/admin/recordings/{unknown}/audio", admin_headers, 404),
        (f"{API}/admin/recordings/{recording_id}/audio", analyst_headers, 403),
    ]
    for url, headers, expected in cases:
        response = await client.get(url, headers=headers)
        assert response.status_code == expected, url
        assert "cache-control" not in response.headers, url


# ---------------------------------------------------------------------------
# Gzip: text compressed, audio, images and octet-stream never
# ---------------------------------------------------------------------------
async def test_gzip_compresses_text_but_skips_audio_images_and_octet_stream() -> None:
    app = FastAPI()
    app.add_middleware(GZipMiddleware, minimum_size=1024, exclude_content_types=GZIP_EXCLUDED_CONTENT_TYPES)
    body = b"a" * 5000
    types = {
        "/text": "text/plain",
        "/svg": "image/svg+xml",  # compressible image, not in Starlette's default exclusions
        "/binary": "application/octet-stream",
        "/audio": "audio/x-unlisted",
    }
    for path, media_type in types.items():
        app.add_api_route(path, lambda media_type=media_type: Response(body, media_type=media_type))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        encodings = {
            path: (await http.get(path, headers={"Accept-Encoding": "gzip"})).headers.get("content-encoding")
            for path in types
        }
    assert encodings == {"/text": "gzip", "/svg": None, "/binary": None, "/audio": None}


def test_the_real_app_uses_the_gzip_exclusions() -> None:
    gzip = next(middleware for middleware in create_app().user_middleware if middleware.cls is GZipMiddleware)
    excluded = gzip.kwargs["exclude_content_types"]
    assert {"audio/*", "image/*", "application/octet-stream"} <= set(excluded)


# ---------------------------------------------------------------------------
# Quota: the middleware is off under test, so these tests mount it on a small app with the real thresholds
# ---------------------------------------------------------------------------
@pytest.fixture
async def quota_client() -> AsyncIterator[AsyncClient]:
    """Client on a small app that has the real global quota middleware, the public routes and a /media mount."""
    rate_limiter.reset()
    app = FastAPI()
    app.add_middleware(GlobalRateLimitMiddleware)
    for path in ("/validation-tasks", "/languages", "/languages/{code}/pack", "/profile-options", "/health"):
        app.add_api_route(f"{API}{path}", lambda: {"ok": True})
    _write_media(MEDIA_FILE)
    app.mount(settings.MEDIA_URL, CrossOriginStaticFiles(directory=settings.MEDIA_ROOT), name="media")
    transport = ASGITransport(app=app, client=(PHONE_IP, 1234))
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    rate_limiter.reset()


async def _statuses(http: AsyncClient, url: str, count: int, headers: dict | None = None) -> list[int]:
    return [(await http.get(url, headers=headers)).status_code for _ in range(count)]


def test_thresholds() -> None:
    assert Settings.model_fields["RATE_LIMIT_PER_MINUTE"].default == 120
    assert Settings.model_fields["RATE_LIMIT_IP_CEILING_PER_MINUTE"].default == 600
    assert PUBLIC_IP_LIMIT_PER_MINUTE == 300


async def test_each_device_has_its_own_quota_on_a_shared_ip(quota_client: AsyncClient) -> None:
    first, second = {"X-Device-Token": "token-phone-one"}, {"X-Device-Token": "token-phone-two"}
    assert await _statuses(quota_client, f"{API}/validation-tasks", 120, first) == [200] * 120
    blocked = await quota_client.get(f"{API}/validation-tasks", headers=first)
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "60"
    assert blocked.json()["error"]["code"] == "trop_de_requetes"
    assert await _statuses(quota_client, f"{API}/validation-tasks", 120, second) == [200] * 120


async def test_a_device_over_its_quota_does_not_use_up_the_ip_ceiling(quota_client: AsyncClient) -> None:
    greedy = {"X-Device-Token": "token-greedy"}
    statuses = await _statuses(quota_client, f"{API}/validation-tasks", 700, greedy)
    assert statuses == [200] * 120 + [429] * 580  # rejected requests are not recorded anywhere
    for phone in range(4):  # 4 * 120 = 480 more: the IP has 600 - 120 = 480 left
        headers = {"X-Device-Token": f"token-phone-{phone}"}
        assert await _statuses(quota_client, f"{API}/validation-tasks", 120, headers) == [200] * 120


async def test_forged_tokens_never_get_past_the_ip_ceiling_of_600(quota_client: AsyncClient) -> None:
    statuses = [
        (await quota_client.get(f"{API}/validation-tasks", headers={"X-Device-Token": f"forged-{i}"})).status_code
        for i in range(650)
    ]
    assert statuses == [200] * 600 + [429] * 50
    bearer = await quota_client.get(f"{API}/validation-tasks", headers={"Authorization": "Bearer forged-session"})
    assert bearer.status_code == 429  # admin sessions share the same ceiling
    assert bearer.headers["retry-after"] == "60"


async def test_the_ip_ceiling_is_read_from_settings(quota_client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "RATE_LIMIT_IP_CEILING_PER_MINUTE", 3)
    statuses = [
        (await quota_client.get(f"{API}/validation-tasks", headers={"X-Device-Token": f"forged-{i}"})).status_code
        for i in range(5)
    ]
    assert statuses == [200, 200, 200, 429, 429]


async def test_admin_sessions_have_their_own_quota(quota_client: AsyncClient) -> None:
    one, two = {"Authorization": "Bearer one"}, {"Authorization": "Bearer two"}
    assert await _statuses(quota_client, f"{API}/validation-tasks", 121, one) == [200] * 120 + [429]
    assert (await quota_client.get(f"{API}/validation-tasks", headers=two)).status_code == 200


async def test_requests_without_credentials_share_the_ip_quota(quota_client: AsyncClient) -> None:
    assert await _statuses(quota_client, f"{API}/validation-tasks", 121) == [200] * 120 + [429]
    device = {"X-Device-Token": "token-phone-one"}
    assert (await quota_client.get(f"{API}/validation-tasks", headers=device)).status_code == 200


@pytest.mark.parametrize("path", ["/languages", "/languages/fuf/pack", "/profile-options"])
async def test_public_routes_use_the_public_ip_bucket(quota_client: AsyncClient, path: str) -> None:
    first = await quota_client.get(f"{API}{path}")
    assert first.headers["x-ratelimit-remaining"] == str(PUBLIC_IP_LIMIT_PER_MINUTE - 1)
    with_token = await quota_client.get(f"{API}{path}", headers={"X-Device-Token": "token-phone-one"})
    assert with_token.headers["x-ratelimit-remaining"] == str(PUBLIC_IP_LIMIT_PER_MINUTE - 2)
    assert await _statuses(quota_client, f"{API}/validation-tasks", 120) == [200] * 120  # private bucket untouched


async def test_public_bucket_answers_429_when_full(quota_client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rate_limiting, "PUBLIC_IP_LIMIT_PER_MINUTE", 3)
    for path in ("/languages", "/languages/fuf/pack", "/profile-options"):
        assert (await quota_client.get(f"{API}{path}")).status_code == 200
    for path in ("/languages", "/languages/fuf/pack", "/profile-options"):
        blocked = await quota_client.get(f"{API}{path}")
        assert blocked.status_code == 429, path
        assert blocked.headers["retry-after"] == "60"
    assert (await quota_client.get(f"{API}/validation-tasks")).status_code == 200


def test_the_real_public_routes_are_in_the_public_bucket() -> None:
    paths = set(create_app().openapi()["paths"])
    for path in (f"{API}/languages", f"{API}/languages/{{code}}/pack", f"{API}/profile-options"):
        assert path in paths
        request = Request({"type": "http", "path": path.replace("{code}", "fuf"), "headers": [], "client": None})
        assert global_quota_checks(request) == [("public:ip:inconnu", PUBLIC_IP_LIMIT_PER_MINUTE)]


async def test_media_is_exempt_and_does_not_block_validation_tasks(quota_client: AsyncClient) -> None:
    device = {"X-Device-Token": "token-phone-one"}
    assert await _statuses(quota_client, f"/media/{MEDIA_FILE}", 200, device) == [200] * 200
    assert await _statuses(quota_client, f"/media/{MEDIA_FILE}", 200) == [200] * 200
    assert await _statuses(quota_client, f"{API}/validation-tasks", 120, device) == [200] * 120
    assert await _statuses(quota_client, f"{API}/validation-tasks", 120) == [200] * 120


async def test_health_is_exempt(quota_client: AsyncClient) -> None:
    assert await _statuses(quota_client, f"{API}/health", 200) == [200] * 200


def test_quota_middleware_is_installed_outside_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    app = FastAPI()
    register_middlewares(app)
    assert GlobalRateLimitMiddleware in [middleware.cls for middleware in app.user_middleware]


async def test_a_real_phone_goes_through_the_quota_with_its_own_device_bucket(seeded: None) -> None:
    rate_limiter.reset()
    app = create_app()
    app.add_middleware(GlobalRateLimitMiddleware)  # off under test: mounted here on the real application
    transport = ASGITransport(app=app, client=(PHONE_IP, 1234))
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        headers = await register_challenger(http)
        response = await http.get(f"{API}/validation-tasks", headers=headers)
    rate_limiter.reset()
    assert response.status_code == 200
    assert response.headers["x-ratelimit-remaining"] == "119"  # first request of this device's 120


# ---------------------------------------------------------------------------
# Redis: one round trip per request
# ---------------------------------------------------------------------------
class RecordingRedis:
    """Stand-in for the async Redis client that records every call made on it."""

    def __init__(self, answer: Any = None, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, tuple]] = []
        self.answer = answer
        self.error = error

    def __getattr__(self, name: str) -> Any:
        async def call(*args: Any) -> Any:
            self.calls.append((name, args))
            if self.error:
                raise self.error
            return self.answer

        return call


@pytest.fixture
def fake_redis(monkeypatch: pytest.MonkeyPatch) -> RecordingRedis:
    redis = RecordingRedis(answer=[1, 119])
    monkeypatch.setattr(rate_limiter, "redis", redis)
    return redis


async def test_a_credentialed_request_costs_one_redis_round_trip(
    quota_client: AsyncClient, fake_redis: RecordingRedis
) -> None:
    response = await quota_client.get(f"{API}/validation-tasks", headers={"X-Device-Token": "token-phone-one"})
    assert response.status_code == 200
    assert response.headers["x-ratelimit-remaining"] == "119"
    assert [name for name, _ in fake_redis.calls] == ["eval"]
    _, (_, key_count, *rest) = fake_redis.calls[0]
    keys, args = rest[:key_count], rest[key_count:]
    assert key_count == 2
    assert keys[0].startswith("ratelimit:device:") and "token-phone-one" not in keys[0]
    assert keys[1] == f"ratelimit:ceiling:ip:{PHONE_IP}"
    assert args[-2:] == [120, 600]


async def test_a_redis_refusal_answers_429(quota_client: AsyncClient, fake_redis: RecordingRedis) -> None:
    fake_redis.answer = [0, 0]
    response = await quota_client.get(f"{API}/validation-tasks")
    assert response.status_code == 429
    assert len(fake_redis.calls) == 1


async def test_exempt_paths_never_reach_redis(quota_client: AsyncClient, fake_redis: RecordingRedis) -> None:
    await quota_client.get(f"/media/{MEDIA_FILE}")
    await quota_client.get(f"{API}/health")
    assert fake_redis.calls == []


async def test_redis_down_falls_back_to_local_counters(quota_client: AsyncClient, fake_redis: RecordingRedis) -> None:
    fake_redis.error = ConnectionError("redis down")
    assert await _statuses(quota_client, f"{API}/validation-tasks", 121) == [200] * 120 + [429]
