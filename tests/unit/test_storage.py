from __future__ import annotations

import base64
import io
from pathlib import Path

import pytest
from PIL import Image

from dxkuma_bot.adapters import storage


def _png(size: tuple[int, int]) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "red").save(buffer, "PNG")
    return buffer.getvalue()


def test_thumbnail_data_url_is_bounded_jpeg() -> None:
    url = storage.thumbnail_data_url(_png((1200, 400)))
    assert url.startswith("data:image/jpeg;base64,")
    with Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))) as image:
        assert max(image.size) <= storage.THUMB_SIDE


async def test_image_url_raises_when_media_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def none(*args: object, **kwargs: object) -> None:
        return None

    monkeypatch.setattr(storage, "media_url", none)
    with pytest.raises(storage.MediaUnavailable):
        await storage.image_url(b"x")


async def test_static_image_url_reads_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def fake(content: bytes) -> str:
        assert content == b"sticker"
        return "qqbot-media://s"

    monkeypatch.setattr(storage, "image_url", fake)
    path = tmp_path / "s.png"
    path.write_bytes(b"sticker")
    assert await storage.static_image_url(path) == "qqbot-media://s"
