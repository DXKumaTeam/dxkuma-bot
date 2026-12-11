from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from dataclasses import dataclass

import orjson
from httpx2 import AsyncClient, TimeoutException

from dxkuma_bot.config import settings

STABLE_TEMPLATES = frozenset({"menu-poster", "setting-picker"})
ANIMATED_TEMPLATES = frozenset({"record-card", "score-list", "bests"})
HEAVY_TEMPLATES = frozenset({"chart-sheet", "record-sheet", "theory-sheet"})


class RenderError(Exception):
    def __init__(self, code: str, status: int | None = None, request_id: str = ""):
        super().__init__(code)
        self.code = code
        self.status = status
        self.request_id = request_id


@dataclass
class Rendered:
    content: bytes
    content_type: str


@dataclass
class _CacheItem:
    value: Rendered
    expires: float


class RenderClient:
    def __init__(self, client: AsyncClient | None = None) -> None:
        self._client = client or AsyncClient(
            base_url=settings.render_base_url,
            timeout=settings.render_timeout,
            headers={"X-Render-Key": settings.render_key, "X-Schema-Version": "1"},
        )
        self._cache: dict[str, _CacheItem] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def render(
        self,
        template: str,
        data: dict,
        *,
        cache_key: str | None = None,
        scene: str = "group",
    ) -> Rendered:
        if template in STABLE_TEMPLATES and cache_key:
            cached = self._cache.get(cache_key)
            if cached and cached.expires > time.monotonic():
                return cached.value
            lock = self._locks.setdefault(cache_key, asyncio.Lock())
            async with lock:
                cached = self._cache.get(cache_key)
                if cached and cached.expires > time.monotonic():
                    return cached.value
                value = await self._call(template, data, scene)
                self._cache[cache_key] = _CacheItem(
                    value, time.monotonic() + settings.render_cache_ttl
                )
                return value
        return await self._call(template, data, scene)

    async def _call(self, template: str, data: dict, scene: str) -> Rendered:
        last: RenderError | None = None
        for attempt in range(2):
            try:
                return await self._once(template, data, scene)
            except RenderError as exc:
                last = exc
                retryable = exc.status is None or exc.status >= 500
                if retryable and exc.code != "NOT_IMPLEMENTED" and attempt == 0:
                    continue
                raise
        raise last or RenderError("RENDER_FAILED")

    async def _once(self, template: str, data: dict, scene: str) -> Rendered:
        request_id = uuid.uuid4().hex
        headers = {"X-Request-Id": request_id, "X-Scene": scene}
        if template in ANIMATED_TEMPLATES:
            timeout = settings.render_timeout_animation
        elif template in HEAVY_TEMPLATES:
            timeout = settings.render_timeout_still
        else:
            timeout = settings.render_timeout
        try:
            response = await self._client.post(
                f"/render/{template}",
                content=orjson.dumps(data),
                headers={**headers, "Content-Type": "application/json"},
                timeout=timeout,
            )
        except TimeoutException as exc:
            raise RenderError("TIMEOUT", None, request_id) from exc
        if response.status_code >= 400:
            code = "RENDER_FAILED"
            with contextlib.suppress(ValueError):
                code = response.json().get("code", code)
            raise RenderError(code, response.status_code, request_id)
        return Rendered(
            response.content, response.headers.get("content-type", "image/jpeg")
        )

    async def health(self) -> bool:
        try:
            response = await self._client.get("/healthz")
        except Exception:
            return False
        return response.status_code == 200

    async def aclose(self) -> None:
        await self._client.aclose()


render_client = RenderClient()
