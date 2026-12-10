"""曲库、别名、封面与音频资源。"""

from __future__ import annotations

import asyncio
import io
import math
import sys
import time
from functools import lru_cache
from typing import Any

import numpy as np
from httpx2 import AsyncClient
from PIL import Image
from pydub import AudioSegment
from pykakasi import kakasi
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dxkuma_bot.adapters.db.models import SongAlias

SONG_LIST_URL = "https://maimai.lxns.net/api/v0/maimai/song/list"
USER_AGENT = "dxkuma-bot (+https://www.dxkuma.bot)"
CACHE_TTL = 300.0

_kks = kakasi()
_lock = asyncio.Lock()
_cache: tuple[float, dict] | None = None


@lru_cache(maxsize=4096)
def readings(char: str) -> tuple[str, ...]:
    values: list[str] = []
    for item in _kks.convert(char):
        for value in item.values():
            if value and value not in values:
                values.append(value)
    return tuple(values)


async def fetch_song_list() -> dict:
    global _cache
    now = time.monotonic()
    if _cache is not None and now - _cache[0] < CACHE_TTL:
        return _cache[1]
    async with _lock:
        now = time.monotonic()
        if _cache is not None and now - _cache[0] < CACHE_TTL:
            return _cache[1]
        async with AsyncClient(
            http2=True, follow_redirects=True, timeout=8.0
        ) as client:
            response = await client.get(
                SONG_LIST_URL,
                params={"notes": "true"},
                headers={"User-Agent": USER_AGENT},
            )
            response.raise_for_status()
            data = response.json()
        _cache = (time.monotonic(), data)
        return data


async def fuzzy_aliases(session: AsyncSession, name: str) -> list[int]:
    found = await session.scalars(
        select(SongAlias.song_id).where(SongAlias.alias.ilike(f"%{name}%"))
    )
    return list(found)


def version_name(version: int, song_list: dict) -> str:
    versions = sorted(
        song_list.get("versions", []), key=lambda item: item["version"]
    )
    for index, item in enumerate(versions):
        upper = (
            versions[index + 1]["version"]
            if index + 1 < len(versions)
            else sys.maxsize
        )
        if item["version"] <= version < upper:
            return item["title"]
    return str(version)


def genre_name(genre: str, song_list: dict) -> str:
    for item in song_list.get("genres", []):
        if item["genre"] == genre:
            return item["title"]
    return genre


TIP_KEYS = (
    "最高等级",
    "谱师",
    "类型",
    "曲师",
    "分类",
    "BPM",
    "初出版本",
    "时长",
)


def tip_value(
    key: str, song: dict, song_list: dict, length: int | None
) -> Any:
    def hardest() -> dict:
        charts = [
            chart
            for charts in song.get("difficulties", {}).values()
            for chart in charts
        ]
        return max(charts, key=lambda chart: chart["level_value"])

    match key:
        case "最高等级":
            return hardest()["level"]
        case "谱师":
            return hardest()["note_designer"]
        case "类型":
            kinds = {
                "dx": "DX",
                "standard": "标准",
                "utage": "宴会场",
            }
            return "、".join(
                kinds[kind]
                for kind, charts in song.get("difficulties", {}).items()
                if len(charts) > 0
            )
        case "曲师":
            return song.get("artist", "")
        case "分类":
            return genre_name(song.get("genre", ""), song_list)
        case "BPM":
            return song.get("bpm", "")
        case "初出版本":
            return version_name(song.get("version", 0), song_list)
        case "时长":
            seconds = (length or 0) // 1000
            minutes, rest = divmod(seconds, 60)
            return f"{minutes}:{rest}"
        case _:
            return ""


def jacket_url(song_id: int) -> str:
    return f"https://assets2.lxns.net/maimai/jacket/{song_id % 10000}.png"


async def fetch_jacket(song_id: int) -> bytes:
    res_id = song_id % 10000
    urls = (
        f"https://assets.awmc.cc/covers/{song_id}.png",
        f"https://maimai.diving-fish.com/covers/{res_id:05d}.png",
        jacket_url(song_id),
    )
    async with AsyncClient(
        http2=True, follow_redirects=True, timeout=8.0
    ) as client:
        for url in urls:
            try:
                response = await client.get(
                    url, headers={"User-Agent": USER_AGENT}
                )
                response.raise_for_status()
            except Exception:
                continue
            return response.content
    raise RuntimeError("jacket unavailable")


async def fetch_music(song_id: int) -> AudioSegment:
    url = f"https://assets2.lxns.net/maimai/music/{song_id % 10000}.mp3"
    async with AsyncClient(
        http2=True, follow_redirects=True, timeout=15.0
    ) as client:
        response = await client.get(url, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
        content = response.content
    return await asyncio.to_thread(
        AudioSegment.from_file, io.BytesIO(content), "mp3"
    )


def audio_length(audio: AudioSegment) -> int:
    return len(audio)


def render_audio_clip(audio: AudioSegment) -> bytes:
    stream = audio.set_frame_rate(8000).set_channels(1).export(format="amr")
    return stream.read()


def cover_crop(
    cover: bytes, rng: np.random.Generator
) -> tuple[bytes, dict[str, int]]:
    scale_base = math.sqrt(rng.integers(16, 26))
    image = Image.open(io.BytesIO(cover)).convert("RGBA")
    try:
        width, height = image.size
        size_x = math.ceil(height / scale_base)
        size_y = math.ceil(width / scale_base)
        pos_x = int(rng.integers(0, height - size_x, endpoint=True))
        pos_y = int(rng.integers(0, width - size_y, endpoint=True))
        piece = image.crop((pos_x, pos_y, pos_x + size_x, pos_y + size_y))
        background = Image.new("RGBA", image.size, (0, 0, 0, 255))
        background.paste(piece, (pos_x, pos_y))
        output = io.BytesIO()
        background.save(output, format="PNG", optimize=True)
        return output.getvalue(), {
            "x": pos_x,
            "y": pos_y,
            "width": size_x,
            "height": size_y,
            "coverWidth": width,
            "coverHeight": height,
        }
    finally:
        image.close()
