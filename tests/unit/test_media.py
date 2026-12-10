from __future__ import annotations

import nonebot
import pytest
from nonebot.adapters.qq import Adapter, Bot
from nonebot.adapters.qq.config import BotInfo

from dxkuma_bot.adapters.nonebot import media


def make_bot() -> Bot:
    return Bot(Adapter(nonebot.get_driver()), "1", BotInfo(id="1", secret="secret"))


def png(tag: bytes) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + tag


def patch_empty_list(bot: Bot, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_list(*, cursor: str | None = None):  # type: ignore[no-untyped-def]
        return type("P", (), {"images": [], "next_cursor": None})()

    monkeypatch.setattr(bot, "get_media_images", fake_list)


@pytest.fixture(autouse=True)
def clear_cache() -> None:
    media.reset_cache()


async def test_media_url_caches_by_content(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = make_bot()
    uploads = 0

    async def fake_upload(*, file_name: str, content_type: str, data: bytes):  # type: ignore[no-untyped-def]
        nonlocal uploads
        uploads += 1
        return type("R", (), {"url": f"qqbot-media://{file_name}", "image_id": "i1"})()

    monkeypatch.setattr(bot, "upload_media_image", fake_upload)
    patch_empty_list(bot, monkeypatch)
    first = await media.media_url(png(b"a"), bot=bot)
    second = await media.media_url(png(b"a"), bot=bot)
    assert first == second
    assert uploads == 1


async def test_media_url_returns_none_for_non_image(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bot = make_bot()
    assert await media.media_url(b"plain", bot=bot) is None


async def test_media_url_falls_back_on_upload_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bot = make_bot()

    async def fake_upload(**kwargs: object):  # type: ignore[no-untyped-def]
        raise RuntimeError("boom")

    monkeypatch.setattr(bot, "upload_media_image", fake_upload)
    patch_empty_list(bot, monkeypatch)
    assert await media.media_url(png(b"a"), bot=bot) is None


async def test_warm_reuses_platform_assets(monkeypatch: pytest.MonkeyPatch) -> None:
    import hashlib

    bot = make_bot()
    content = png(b"z")
    key = hashlib.sha256(content).hexdigest()[: media.KEY_LEN]
    uploads = 0

    async def fake_list(*, cursor: str | None = None):  # type: ignore[no-untyped-def]
        image = type(
            "I",
            (),
            {
                "file_name": f"dxk-{key}.png",
                "url": "qqbot-media://warm",
                "image_id": "w0",
            },
        )()
        return type("P", (), {"images": [image], "next_cursor": None})()

    async def fake_upload(**kwargs: object):  # type: ignore[no-untyped-def]
        nonlocal uploads
        uploads += 1
        return type("R", (), {"url": "qqbot-media://new", "image_id": "i1"})()

    monkeypatch.setattr(bot, "get_media_images", fake_list)
    monkeypatch.setattr(bot, "upload_media_image", fake_upload)

    assert await media.media_url(content, bot=bot) == "qqbot-media://warm"
    assert uploads == 0


async def test_cache_evicts_oldest(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = make_bot()
    deleted: list[str] = []
    counter = 0

    async def fake_upload(*, file_name: str, content_type: str, data: bytes):  # type: ignore[no-untyped-def]
        nonlocal counter
        counter += 1
        return type(
            "R", (), {"url": f"qqbot-media://{counter}", "image_id": f"i{counter}"}
        )()

    async def fake_delete(*, image_id: str) -> None:
        deleted.append(image_id)

    monkeypatch.setattr(media, "CACHE_LIMIT", 2)
    monkeypatch.setattr(bot, "upload_media_image", fake_upload)
    monkeypatch.setattr(bot, "delete_media_image", fake_delete)
    patch_empty_list(bot, monkeypatch)

    await media.media_url(png(b"a"), bot=bot)
    await media.media_url(png(b"b"), bot=bot)
    await media.media_url(png(b"c"), bot=bot)

    assert deleted == ["i1"]
