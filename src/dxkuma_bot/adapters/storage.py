from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from aiobotocore.session import get_session

from dxkuma_bot.adapters.nonebot.media import media_url
from dxkuma_bot.config import settings

_client = None


async def _get_client():
    global _client
    if _client is None:
        session = get_session()
        _client = await session.create_client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
        ).__aenter__()
    return _client


def public_url(key: str) -> str:
    return f"{settings.s3_public_url.rstrip('/')}/{key}"


async def upload_bytes_async(content: bytes, key: str) -> str:
    client = await _get_client()
    await client.put_object(
        Bucket=settings.s3_bucket, Key=key, Body=content, ContentType="image/png"
    )
    return public_url(key)


async def upload_bytes(content: bytes, prefix: str) -> str:
    return await upload_bytes_async(content, f"{prefix}/{uuid.uuid4().hex}.png")


_url_cache: dict[str, str] = {}


async def upload_static_image(path: Path) -> str:
    content = await asyncio.to_thread(path.read_bytes)
    # 平台素材会随 LRU 被删，不能只记 URL；按内容哈希每次重新查缓存。
    url = await media_url(content)
    if url is not None:
        return url
    cached = _url_cache.get(str(path))
    if cached:
        return cached
    url = await upload_bytes_async(content, f"static/{path.name}")
    _url_cache[str(path)] = url
    return url
