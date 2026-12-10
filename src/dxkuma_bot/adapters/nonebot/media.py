"""平台素材图片：把渲染结果转存为 ``qqbot-media://`` 引用。

平台素材最多 100 张、按最后引用时间滑动过期 90 天，所以这里按内容哈希做
LRU 缓存并主动删除最旧的一张。上传失败时返回 ``None``，由调用方回退到 S3。
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from nonebot.adapters.qq import Bot
from nonebot.matcher import current_bot

from dxkuma_bot.config import settings

MediaImageContentType = Literal["image/png", "image/jpeg", "image/gif", "image/webp"]

MAX_MEDIA_BYTES = 10 * 1000 * 1000
CACHE_LIMIT = 64
KEY_LEN = 24
_HEX = frozenset("0123456789abcdef")

_SUFFIX_BY_TYPE: dict[str, str] = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}

logger = logging.getLogger("dxkuma_bot.media")

_cache: OrderedDict[str, tuple[str, str]] = OrderedDict()
_locks: dict[str, asyncio.Lock] = {}
_warmed: set[str] = set()


@dataclass
class _Uploaded:
    url: str
    image_id: str


def sniff_image_type(content: bytes) -> MediaImageContentType | None:
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return None


def _bot_or_none() -> Bot | None:
    try:
        return cast(Bot, current_bot.get())
    except LookupError:
        return None


async def _evict(bot: Bot) -> None:
    while len(_cache) >= CACHE_LIMIT:
        _, entry = _cache.popitem(last=False)
        url, image_id = entry
        try:
            await bot.delete_media_image(image_id=image_id)
        except Exception:
            logger.warning("删除旧素材失败 url=%s", url, exc_info=True)


async def _warm(bot: Bot) -> None:
    """进程重启后按文件名哈希重建缓存，避免重复上传挤爆 100 张上限。"""
    if bot.self_id in _warmed:
        return
    _warmed.add(bot.self_id)
    cursor: str | None = None
    while True:
        try:
            page = await bot.get_media_images(cursor=cursor)
        except Exception:
            logger.warning("素材列表读取失败", exc_info=True)
            return
        for image in page.images:
            if not image.file_name:
                continue
            stem = Path(image.file_name).stem
            if not stem.startswith("dxk-"):
                continue
            key = stem[4:]
            if len(key) == KEY_LEN and set(key) <= _HEX:
                _cache.setdefault(f"{bot.self_id}:{key}", (image.url, image.image_id))
        if not page.next_cursor:
            return
        cursor = page.next_cursor


async def _upload(
    bot: Bot, cache_key: str, key: str, content: bytes
) -> _Uploaded | None:
    content_type = sniff_image_type(content)
    if content_type is None or len(content) > MAX_MEDIA_BYTES:
        return None
    suffix = _SUFFIX_BY_TYPE[content_type]
    try:
        result = await bot.upload_media_image(
            file_name=f"dxk-{key}{suffix}",
            content_type=content_type,
            data=content,
        )
    except Exception:
        logger.warning("平台素材上传失败，回退 S3", exc_info=True)
        return None
    await _evict(bot)
    _cache[cache_key] = (result.url, result.image_id)
    return _Uploaded(result.url, result.image_id)


async def media_url(content: bytes, *, bot: Bot | None = None) -> str | None:
    """返回可写进 Markdown 的 ``qqbot-media://`` 引用；不可用时返回 ``None``。"""
    bot = bot or _bot_or_none()
    if bot is None or not settings.use_platform_media:
        return None
    if len(content) > MAX_MEDIA_BYTES or sniff_image_type(content) is None:
        return None
    digest = hashlib.sha256(content).hexdigest()
    prefix = digest[:KEY_LEN]
    key = f"{bot.self_id}:{prefix}"
    cached = _cache.get(key)
    if cached is not None:
        _cache.move_to_end(key)
        return cached[0]
    if bot.self_id not in _warmed:
        await _warm(bot)
        cached = _cache.get(key)
        if cached is not None:
            _cache.move_to_end(key)
            return cached[0]
    lock = _locks.setdefault(key, asyncio.Lock())
    try:
        async with lock:
            cached = _cache.get(key)
            if cached is not None:
                _cache.move_to_end(key)
                return cached[0]
            uploaded = await _upload(bot, key, prefix, content)
            return uploaded.url if uploaded else None
    finally:
        if not lock.locked():
            _locks.pop(key, None)


def reset_cache() -> None:
    _warmed.clear()
    _cache.clear()
    _locks.clear()
