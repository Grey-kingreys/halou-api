"""Tests de /media, /metrics et du schéma OpenAPI quand ENVIRONMENT=production."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.main import create_app


METRICS_TOKEN = "test-metrics-token"


@pytest.fixture
async def production_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "METRICS_TOKEN", METRICS_TOKEN)
    settings.MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    (settings.MEDIA_ROOT / "prod-check.txt").write_text("hello", encoding="utf-8")
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_media_is_served_in_production_with_cross_origin_policy(production_client: AsyncClient) -> None:
    response = await production_client.get(f"{settings.MEDIA_URL}/prod-check.txt")
    assert response.status_code == 200
    assert response.text == "hello"
    assert response.headers["cross-origin-resource-policy"] == "cross-origin"


async def test_metrics_in_production_requires_the_bearer_token(production_client: AsyncClient) -> None:
    assert (await production_client.get("/metrics")).status_code == 404
    assert (await production_client.get("/metrics", headers={"Authorization": "Bearer wrong"})).status_code == 404
    allowed = await production_client.get("/metrics", headers={"Authorization": f"Bearer {METRICS_TOKEN}"})
    assert allowed.status_code == 200


async def test_metrics_in_production_without_configured_token_is_404(
    production_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "METRICS_TOKEN", "")
    assert (await production_client.get("/metrics", headers={"Authorization": "Bearer "})).status_code == 404


async def test_openapi_is_disabled_in_production(production_client: AsyncClient) -> None:
    assert (await production_client.get(f"{settings.API_V1_PREFIX}/openapi.json")).status_code == 404
