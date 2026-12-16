"""Tests des missions de démonstration créées au démarrage (init_db avec DEMO_MISSIONS)."""

from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.core.constants import ContentStatus, PromptKind
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.prompt import Prompt
from app.database.models.collection.recording import Recording
from app.database.models.common.user import User
from app.database.session import session_scope
from scripts.init_db import ensure_roles_and_admin
from scripts.seed_missions import ensure_demo_missions


async def prompts() -> list[Prompt]:
    async with session_scope() as session:
        return list((await session.execute(select(Prompt))).scalars())


async def test_flag_false_creates_no_mission(db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "DEMO_MISSIONS", False)
    await ensure_roles_and_admin()
    assert await prompts() == []


async def test_flag_true_creates_missions_for_active_languages_only_and_is_idempotent(
    db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "DEMO_MISSIONS", True)
    await ensure_roles_and_admin()
    created = await prompts()
    # fuf, sus, emk are active; kpl starts inactive and gets nothing
    assert len(created) == 12
    assert {p.language_code for p in created} == {"fuf", "sus", "emk"}
    assert all(p.status == ContentStatus.PUBLISHED and p.audio_url == "/media/prompts/demo/bip.wav" for p in created)
    fuf = {p.theme: p for p in created if p.language_code == "fuf"}
    assert set(fuf) == {"chaise", "riz", "visage", "salutations"}
    assert fuf["chaise"].kind == PromptKind.DESCRIBE_IMAGE
    assert fuf["chaise"].image_url == "/media/prompts/demo/images/chaise.jpg"
    assert (fuf["chaise"].word_fr, fuf["chaise"].sentence_fr) == ("chaise", "Une chaise en bois.")
    assert fuf["salutations"].kind == PromptKind.REPEAT and fuf["salutations"].image_url is None
    assert (settings.MEDIA_ROOT / "prompts" / "demo" / "bip.wav").is_file()
    assert (settings.MEDIA_ROOT / "prompts" / "demo" / "images" / "visage.jpg").is_file()

    # Only missions: no contributor, voice, or extra back-office account beyond the initial super admin
    async with session_scope() as session:
        assert (await session.execute(select(func.count()).select_from(Contributor))).scalar_one() == 0
        assert (await session.execute(select(func.count()).select_from(Recording))).scalar_one() == 0
        assert (await session.execute(select(func.count()).select_from(User))).scalar_one() == 1

    # Second run: no duplicate, and a mission edited by an admin is left untouched
    async with session_scope() as session:
        edited = (await session.execute(select(Prompt).where(Prompt.theme == "riz"))).scalars().first()
        assert edited is not None
        edited.word_fr = "riz du Fouta"
        edited.status = ContentStatus.UNPUBLISHED
        edited_id = edited.id
    await ensure_roles_and_admin()
    again = await prompts()
    assert len(again) == 12
    kept = next(p for p in again if p.id == edited_id)
    assert kept.word_fr == "riz du Fouta" and kept.status == ContentStatus.UNPUBLISHED


async def test_unwritable_media_volume_does_not_crash(
    db: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("file in the way")
    monkeypatch.setattr(settings, "MEDIA_ROOT", blocker / "media")
    monkeypatch.setattr(settings, "DEMO_MISSIONS", True)
    await ensure_roles_and_admin()
    assert await prompts() == []


async def test_seed_helper_refresh_updates_labels(db: None) -> None:
    await ensure_roles_and_admin()
    assert await ensure_demo_missions() == 12
    async with session_scope() as session:
        chair = (await session.execute(select(Prompt).where(Prompt.theme == "chaise"))).scalars().first()
        assert chair is not None
        chair.word_fr = "autre"
    assert await ensure_demo_missions(refresh_existing=True) == 0
    async with session_scope() as session:
        words = (await session.execute(select(Prompt.word_fr).where(Prompt.theme == "chaise"))).scalars().all()
        assert set(words) == {"chaise"}
