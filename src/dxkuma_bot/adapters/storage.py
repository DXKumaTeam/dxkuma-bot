"""图片 URL 通道：一律转存平台素材（``qqbot-media://``）。

渲染器和本地静态图都走这里；平台素材不可用时抛 :class:`MediaUnavailable`，
由调用方降级为文本或另发媒体消息。渲染器拉不到 ``qqbot-media://``，
需要它下载的图（如 gallery 缩略图）用 data URI。
"""

from __future__ import annotations

import asyncio
import base64
import io
from pathlib import Path

from PIL import Image as PILImage

from dxkuma_bot.adapters.nonebot.media import media_url

THUMB_SIDE = 500


class MediaUnavailable(Exception):
    pass


async def image_url(content: bytes) -> str:
    url = await media_url(content)
    if url is None:
        raise MediaUnavailable
    return url


async def static_image_url(path: Path) -> str:
    return await image_url(await asyncio.to_thread(path.read_bytes))


def thumbnail_data_url(content: bytes) -> str:
    """给渲染器用的缩略图 data URI（fetch 支持 data:）。"""
    with PILImage.open(io.BytesIO(content)) as image:
        image.thumbnail((THUMB_SIDE, THUMB_SIDE))
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()
