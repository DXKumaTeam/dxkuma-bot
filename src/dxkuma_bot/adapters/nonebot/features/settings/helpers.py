"""lxns 收藏品列表：优先复用 maimai 数据模块，否则直连或拼 URL。"""

from __future__ import annotations

import importlib
import inspect
import time
from collections.abc import Callable

import httpx2

KINDS = {"plate": "姓名框", "frame": "背景", "icon": "头像"}
ASSET_URL = "https://assets2.lxns.net/maimai/{kind}/{item}.png"
API_URL = "https://maimai.lxns.net/api/v0/maimai/{kind}/list"
CACHE_TTL = 600.0

Cache = tuple[float, list[dict]]
_cache: dict[str, Cache] = {}

_EXTERNAL: Callable[[str], object] | None = None
_LOADED = False
_URL_BUILDERS: dict[str, Callable[[int], str]] = {}


def _maimai_data():
    for module_name in (
        "dxkuma_bot.domain.maimai_data",
        "dxkuma_bot.adapters.maimai_data",
        "dxkuma_bot.adapters.http.maimai_data",
    ):
        try:
            return importlib.import_module(module_name)
        except ImportError:
            continue
    return None


def _url_builder(kind: str) -> Callable[[int], str] | None:
    if kind in _URL_BUILDERS:
        return _URL_BUILDERS[kind]
    module = _maimai_data()
    builder = getattr(module, f"{kind}_url", None) if module else None
    if callable(builder):
        _URL_BUILDERS[kind] = builder
        return builder
    return None


def asset_url(kind: str, item_id: str) -> str:
    builder = _url_builder(kind)
    if builder is not None:
        try:
            return builder(int(item_id))
        except (TypeError, ValueError):
            pass
    return ASSET_URL.format(kind=kind, item=item_id)


def fallback(kind: str) -> list[dict]:
    label = KINDS.get(kind, kind)
    return [
        {
            "id": str(index),
            "name": f"{label}{index}",
            "url": asset_url(kind, str(index)),
        }
        for index in range(1, 26)
    ]


def _external_getter() -> Callable[[str], object] | None:
    global _EXTERNAL, _LOADED
    if _LOADED:
        return _EXTERNAL
    _LOADED = True
    module = _maimai_data()
    getter = getattr(module, "get_collections", None) if module else None
    if callable(getter):
        _EXTERNAL = getter
    return _EXTERNAL


def _normalize(kind: str, data: object) -> list[dict]:
    raw = data
    if isinstance(raw, dict):
        raw = raw.get(f"{kind}s") or raw.get("data") or raw
        if isinstance(raw, dict):
            raw = raw.get("items") or raw.get("list") or []
    if not isinstance(raw, list):
        raw = []
    items: list[dict] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        item_id = entry.get("id")
        if item_id is None:
            continue
        value = str(item_id)
        items.append(
            {
                "id": value,
                "name": str(entry.get("name") or value),
                "url": str(entry.get("url") or asset_url(kind, value)),
            }
        )
    return items


async def _from_external(kind: str) -> list[dict]:
    getter = _external_getter()
    if getter is None:
        return []
    value = getter(kind)
    if inspect.isawaitable(value):
        value = await value
    return _normalize(kind, value)


async def _from_lxns(kind: str) -> list[dict]:
    async with httpx2.AsyncClient(timeout=3.0) as client:
        response = await client.get(API_URL.format(kind=kind))
    if not response.is_success:
        return []
    return _normalize(kind, response.json())


async def fetch_collections(kind: str) -> list[dict]:
    now = time.monotonic()
    cached = _cache.get(kind)
    if cached and cached[0] > now:
        return cached[1]
    for loader in (_from_external, _from_lxns):
        try:
            items = await loader(kind)
        except Exception:
            continue
        if items:
            _cache[kind] = (now + CACHE_TTL, items)
            return items
    items = fallback(kind)
    _cache[kind] = (now + 60.0, items)
    return items


async def download(url: str) -> bytes | None:
    try:
        async with httpx2.AsyncClient(timeout=3.0) as client:
            response = await client.get(url)
    except Exception:
        return None
    if not response.is_success:
        return None
    return response.content
