"""maimai 静态上游数据、别名与渲染载荷工具。

曲库、别名、chart_stats 等静态数据直连上游，内存缓存 300 秒并落盘到
``cache/Data``；不写数据库。Lemonkuma 返回的成绩 DTO 在这里统一归一化成
渲染器契约所需的 payload。
"""

from __future__ import annotations

import asyncio
import bisect
import json
import time
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import orjson
import zhconv
from httpx2 import URL, AsyncClient, HTTPError

from dxkuma_bot.adapters.nonebot.ctx import Ctx
from dxkuma_bot.adapters.nonebot.send import (
    escape_markdown,
    image_line,
    inline_image,
    scaled_size,
)
from dxkuma_bot.adapters.storage import MediaUnavailable, static_image_url
from dxkuma_bot.config import settings

USER_AGENT = "dxkuma-bot (+https://www.dxkuma.bot)"
MAX_FETCH_ATTEMPTS = 3
MEMORY_TTL = 300.0
ALIAS_TTL = 300.0

MUSIC_LIST_URL = "https://maimai.lxns.net/api/v0/maimai/song/list"
ALIAS_LXNS_URL = "https://maimai.lxns.net/api/v0/maimai/alias/list"
ALIAS_YCN_URL = "https://www.yuzuchan.moe/api/maimaidx/maimaidxalias"
ALIAS_DXRATING_URL = "https://miruku.dxrating.net/api/v1/aliases"
JACKET_URL = "https://assets2.lxns.net/maimai/jacket/{}.png"

_MEMORY: dict[str, tuple[float, Any]] = {}
_LOCKS: dict[str, asyncio.Lock] = {}
_ALIAS_LOCK = asyncio.Lock()
_ALIASES: tuple[float, list[tuple[str, int]]] | None = None
_MUSIC_LOCK = asyncio.Lock()
_CHART_STATS_LOCK = asyncio.Lock()

DIFFICULTY_INDEX = {"绿": 0, "黄": 1, "红": 2, "紫": 3, "白": 4, "宴": 5}
INDEX_DIFFICULTY = "绿黄红紫白"
SONG_TYPE_RENDER = {"standard": 0, "dx": 2, "utage": 3}
COMBO_BITS = {
    "none": 0,
    "fc": 1,
    "fcp": 2,
    "ap": 3,
    "app": 4,
}
SYNC_BITS = {
    "none": 0,
    "sync": 1,
    "fs": 2,
    "fsp": 3,
    "fsd": 4,
    "fsdp": 5,
}
RANK_INDEX = {
    "d": 0,
    "c": 1,
    "b": 2,
    "bb": 3,
    "bbb": 4,
    "a": 5,
    "aa": 6,
    "aaa": 7,
    "s": 8,
    "sp": 9,
    "ss": 10,
    "ssp": 11,
    "sss": 12,
    "sssp": 13,
}
RANK_NAMES = [
    "D",
    "C",
    "B",
    "BB",
    "BBB",
    "A",
    "AA",
    "AAA",
    "S",
    "SPlus",
    "SS",
    "SSPlus",
    "SSS",
    "SSSPlus",
]
GRADE_RANKS = [
    "Beginner",
    "FirstDan",
    "SecondDan",
    "ThirdDan",
    "FourthDan",
    "FifthDan",
    "SixthDan",
    "SeventhDan",
    "EighthDan",
    "NinthDan",
    "TenthDan",
    "TrueFirstDan",
    "TrueSecondDan",
    "TrueThirdDan",
    "TrueFourthDan",
    "TrueFifthDan",
    "TrueSixthDan",
    "TrueSeventhDan",
    "TrueEighthDan",
    "TrueNinthDan",
    "TrueTenthDan",
    "TrueKaiden",
    "HiddenKaiden",
]
CLASS_RANKS = [
    "B5",
    "B4",
    "B3",
    "B2",
    "B1",
    "A5",
    "A4",
    "A3",
    "A2",
    "A1",
    "S5",
    "S4",
    "S3",
    "S2",
    "S1",
    "SS5",
    "SS4",
    "SS3",
    "SS2",
    "SS1",
    "SSS5",
    "SSS4",
    "SSS3",
    "SSS2",
    "SSS1",
    "Legend",
]
TITLE_COLORS = ("Normal", "Bronze", "Silver", "Gold", "Rainbow")
DX_RATING_RANKS = (
    (1000, "White"),
    (2000, "Blue"),
    (4000, "Green"),
    (7000, "Yellow"),
    (10000, "Red"),
    (12000, "Purple"),
    (13000, "Bronze"),
    (14000, "Silver"),
    (14500, "Gold"),
    (15000, "Platinum"),
)
DX_RATING_NAMES = [
    "White",
    "Blue",
    "Green",
    "Yellow",
    "Red",
    "Purple",
    "Bronze",
    "Silver",
    "Gold",
    "Platinum",
    "Rainbow",
]
RATING_FACTORS = {
    0: 0.0,
    1: 50.0,
    2: 60.0,
    3: 70.0,
    4: 75.0,
    5: 80.0,
    6: 90.0,
    7: 94.0,
    8: 97.0,
    9: 98.0,
    10: 99.0,
    11: 99.5,
    12: 100.0,
    13: 100.5,
    14: 100.5,
}
VERSION_MAP: dict[str, frozenset[str]] = {
    "真": frozenset({"maimai", "maimai PLUS"}),
    "超": frozenset({"maimai GreeN", "GreeN"}),
    "檄": frozenset({"maimai GreeN PLUS", "GreeN PLUS"}),
    "橙": frozenset({"maimai ORANGE", "ORANGE"}),
    "晓": frozenset({"maimai ORANGE PLUS", "ORANGE PLUS"}),
    "桃": frozenset({"maimai PiNK", "PiNK"}),
    "樱": frozenset({"maimai PiNK PLUS", "PiNK PLUS"}),
    "紫": frozenset({"maimai MURASAKi", "MURASAKi"}),
    "堇": frozenset({"maimai MURASAKi PLUS", "MURASAKi PLUS"}),
    "白": frozenset({"maimai MiLK", "MiLK"}),
    "雪": frozenset({"maimai MiLK PLUS", "MiLK PLUS"}),
    "辉": frozenset({"maimai FiNALE", "FiNALE"}),
    "熊": frozenset({"maimai でらっくす", "舞萌DX"}),
    "华": frozenset({"maimai でらっくす", "舞萌DX"}),
    "爽": frozenset(
        {"maimai でらっくす PLUS", "maimai でらっくす Splash", "舞萌DX 2021"}
    ),
    "煌": frozenset(
        {"maimai でらっくす PLUS", "maimai でらっくす Splash", "舞萌DX 2021"}
    ),
    "宙": frozenset(
        {"maimai でらっくす Splash PLUS", "maimai でらっくす UNiVERSE", "舞萌DX 2022"}
    ),
    "星": frozenset(
        {"maimai でらっくす Splash PLUS", "maimai でらっくす UNiVERSE", "舞萌DX 2022"}
    ),
    "祭": frozenset(
        {
            "maimai でらっくす UNiVERSE PLUS",
            "maimai でらっくす FESTiVAL",
            "舞萌DX 2023",
        }
    ),
    "祝": frozenset(
        {
            "maimai でらっくす UNiVERSE PLUS",
            "maimai でらっくす FESTiVAL",
            "舞萌DX 2023",
        }
    ),
    "双": frozenset(
        {"maimai でらっくす FESTiVAL PLUS", "maimai でらっくす BUDDiES", "舞萌DX 2024"}
    ),
    "宴": frozenset(
        {"maimai でらっくす FESTiVAL PLUS", "maimai でらっくす BUDDiES", "舞萌DX 2024"}
    ),
    "镜": frozenset(
        {"maimai でらっくす BUDDiES PLUS", "maimai でらっくす PRiSM", "舞萌DX 2025"}
    ),
    "彩": frozenset({"maimai でらっくす PRiSM PLUS", "舞萌DX 2026"}),
    "舞": frozenset(
        {
            "maimai",
            "maimai PLUS",
            "maimai GreeN",
            "maimai GreeN PLUS",
            "maimai ORANGE",
            "maimai ORANGE PLUS",
            "maimai PiNK",
            "maimai PiNK PLUS",
            "maimai MURASAKi",
            "maimai MURASAKi PLUS",
            "maimai MiLK",
            "maimai MiLK PLUS",
            "maimai FiNALE",
            "GreeN",
            "GreeN PLUS",
            "ORANGE",
            "ORANGE PLUS",
            "PiNK",
            "PiNK PLUS",
            "MURASAKi",
            "MURASAKi PLUS",
            "MiLK",
            "MiLK PLUS",
            "FiNALE",
        }
    ),
    "霸": frozenset(
        {
            "maimai",
            "maimai PLUS",
            "maimai GreeN",
            "maimai GreeN PLUS",
            "maimai ORANGE",
            "maimai ORANGE PLUS",
            "maimai PiNK",
            "maimai PiNK PLUS",
            "maimai MURASAKi",
            "maimai MURASAKi PLUS",
            "maimai MiLK",
            "maimai MiLK PLUS",
            "maimai FiNALE",
            "GreeN",
            "GreeN PLUS",
            "ORANGE",
            "ORANGE PLUS",
            "PiNK",
            "PiNK PLUS",
            "MURASAKi",
            "MURASAKi PLUS",
            "MiLK",
            "MiLK PLUS",
            "FiNALE",
        }
    ),
}
_REACTIONS = Path("resources") / "reactions"


def days_cache_dir(key: str) -> Path:
    return Path("cache") / "Data" / key


def _json_files(directory: Path) -> list[str]:
    try:
        return sorted(
            entry.name for entry in directory.iterdir() if entry.suffix == ".json"
        )
    except OSError:
        return []


def _read_json(path: Path) -> Any:
    return orjson.loads(path.read_bytes())


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(orjson.dumps(data))


def _drop(path: Path) -> None:
    path.unlink(missing_ok=True)


async def _latest_json(cache_dir: Path, files: list[str]) -> Any | None:
    for name in reversed(files):
        try:
            return await asyncio.to_thread(_read_json, cache_dir / name)
        except (OSError, orjson.JSONDecodeError):
            continue
    return None


async def _get_data(key: str, url: str | URL, params: dict | None = None) -> Any:
    now = time.monotonic()
    cached = _MEMORY.get(key)
    if cached is not None and now - cached[0] < MEMORY_TTL:
        return cached[1]
    lock = _LOCKS.setdefault(key, asyncio.Lock())
    async with lock:
        now = time.monotonic()
        cached = _MEMORY.get(key)
        if cached is not None and now - cached[0] < MEMORY_TTL:
            return cached[1]

        cache_dir = days_cache_dir(key)
        today = datetime.now(ZoneInfo(settings.timezone)).date().isoformat()
        cache_path = cache_dir / f"{today}.json"
        etag_path = cache_dir / ".etag"
        headers = {"User-Agent": USER_AGENT}
        if await asyncio.to_thread(etag_path.is_file):
            etag = await asyncio.to_thread(etag_path.read_text, "utf-8")
            headers["If-None-Match"] = etag.strip().removeprefix("W/")
        elif await asyncio.to_thread(cache_path.is_file):
            try:
                result = await asyncio.to_thread(_read_json, cache_path)
            except (OSError, orjson.JSONDecodeError):
                await asyncio.to_thread(_drop, cache_path)
            else:
                _MEMORY[key] = (now, result)
                return result

        files = await asyncio.to_thread(_json_files, cache_dir)
        for attempt in range(MAX_FETCH_ATTEMPTS):
            async with AsyncClient(
                http2=True, follow_redirects=True, timeout=10.0
            ) as session:
                try:
                    response = await session.get(url, headers=headers, params=params)
                except HTTPError:
                    fallback = await _latest_json(cache_dir, files)
                    if fallback is not None:
                        _MEMORY[key] = (now, fallback)
                        return fallback
                    if attempt + 1 < MAX_FETCH_ATTEMPTS:
                        await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                if response.is_error or response.status_code == 304:
                    fallback = await _latest_json(cache_dir, files)
                    if fallback is not None:
                        _MEMORY[key] = (now, fallback)
                        return fallback
                    if attempt + 1 < MAX_FETCH_ATTEMPTS:
                        await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                etag = response.headers.get("etag")
                if etag:
                    await asyncio.to_thread(
                        etag_path.parent.mkdir, parents=True, exist_ok=True
                    )
                    await asyncio.to_thread(etag_path.write_text, etag, "utf-8")
                try:
                    result = await asyncio.to_thread(response.json)
                except (ValueError, json.JSONDecodeError):
                    fallback = await _latest_json(cache_dir, files)
                    if fallback is not None:
                        _MEMORY[key] = (now, fallback)
                        return fallback
                    if attempt + 1 < MAX_FETCH_ATTEMPTS:
                        await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                await asyncio.to_thread(_write_json, cache_path, result)
                for name in files:
                    path = cache_dir / name
                    if path != cache_path:
                        await asyncio.to_thread(_drop, path)
                _MEMORY[key] = (now, result)
                return result
    raise RuntimeError(f"Failed to fetch data from {url} after retries")


def _convert_lxns_to_df_songs(lxns_data: dict) -> list[dict]:
    songs = lxns_data.get("songs", [])
    versions = lxns_data.get("versions", [])
    genres = lxns_data.get("genres", [])
    sorted_versions = sorted((v["version"], v["title"]) for v in versions)
    genre_map = {g["genre"]: g["title"] for g in genres}

    result: list[dict] = []
    for song in songs:
        song_id = song["id"]
        difficulties = song.get("difficulties", {})
        if song_id > 100000:
            utage_diffs = difficulties.get("utage", [])
            if not utage_diffs:
                continue
            charts, ds, level = _convert_utage_difficulties(utage_diffs)
            result.append(
                _make_df_song(
                    str(song_id),
                    song,
                    "DX",
                    charts,
                    ds,
                    level,
                    sorted_versions,
                    genre_map,
                    genre="宴会場",
                )
            )
            continue
        std_diffs = difficulties.get("standard", [])
        if std_diffs:
            charts, ds, level = _convert_difficulties(std_diffs)
            result.append(
                _make_df_song(
                    str(song_id),
                    song,
                    "SD",
                    charts,
                    ds,
                    level,
                    sorted_versions,
                    genre_map,
                )
            )
        dx_diffs = difficulties.get("dx", [])
        if dx_diffs:
            charts, ds, level = _convert_difficulties(dx_diffs)
            result.append(
                _make_df_song(
                    str(song_id + 10000),
                    song,
                    "DX",
                    charts,
                    ds,
                    level,
                    sorted_versions,
                    genre_map,
                )
            )
    return result


def _convert_difficulties(
    diffs: list[dict],
) -> tuple[list[dict], list[float], list[str]]:
    charts: list[dict] = []
    ds: list[float] = []
    level: list[str] = []
    for diff in diffs:
        index = diff.get("difficulty", 0)
        while len(charts) <= index:
            charts.append({"notes": [], "charter": ""})
            ds.append(0.0)
            level.append("")
        notes = diff.get("notes")
        if notes:
            charts[index] = {
                "notes": [
                    notes.get("tap", 0),
                    notes.get("hold", 0),
                    notes.get("slide", 0),
                    notes.get("touch", 0),
                    notes.get("break", 0),
                ],
                "charter": diff.get("note_designer", "-"),
            }
        else:
            charts[index] = {
                "notes": [],
                "charter": diff.get("note_designer", "-"),
            }
        ds[index] = diff.get("level_value", 0.0)
        level[index] = diff.get("level", "")
    return charts, ds, level


def _convert_utage_difficulties(
    diffs: list[dict],
) -> tuple[list[dict], list[float], list[str]]:
    charts: list[dict] = []
    ds: list[float] = []
    level: list[str] = []
    for diff in diffs:
        if diff.get("is_buddy"):
            buddy = diff.get("notes", {})
            for side in ("left", "right"):
                notes = buddy.get(side, {})
                charts.append(
                    {
                        "notes": [
                            notes.get("tap", 0),
                            notes.get("hold", 0),
                            notes.get("slide", 0),
                            notes.get("touch", 0),
                            notes.get("break", 0),
                        ],
                        "charter": diff.get("note_designer", "-"),
                    }
                )
                ds.append(diff.get("level_value", 0.0))
                level.append(diff.get("level", "?"))
        else:
            notes = diff.get("notes", {})
            charts.append(
                {
                    "notes": [
                        notes.get("tap", 0),
                        notes.get("hold", 0),
                        notes.get("slide", 0),
                        notes.get("touch", 0),
                        notes.get("break", 0),
                    ],
                    "charter": diff.get("note_designer", "-"),
                }
            )
            ds.append(diff.get("level_value", 0.0))
            level.append(diff.get("level", "?"))
    return charts, ds, level


def _version_floor_title(
    sorted_versions: list[tuple[int, str]], version_number: int | None
) -> str:
    if version_number is None or not sorted_versions:
        return ""
    for number, title in sorted_versions:
        if number == version_number:
            return title
    index = bisect.bisect_left(sorted_versions, (version_number, "\U0010ffff")) - 1
    return sorted_versions[max(index, 0)][1]


def _make_df_song(
    song_id: str,
    song: dict,
    song_type: str,
    charts: list[dict],
    ds: list[float],
    level: list[str],
    sorted_versions: list[tuple[int, str]],
    genre_map: dict[str, str],
    genre: str | None = None,
) -> dict:
    return {
        "id": song_id,
        "title": song.get("title", ""),
        "type": song_type,
        "ds": ds,
        "level": level,
        "cids": [],
        "charts": charts,
        "basic_info": {
            "title": song.get("title", ""),
            "artist": song.get("artist", ""),
            "genre": genre
            if genre is not None
            else genre_map.get(song.get("genre", ""), song.get("genre", "")),
            "bpm": song.get("bpm", 0),
            "release_date": "",
            "from": _version_floor_title(sorted_versions, song.get("version")),
            "version_number": song.get("version", 0),
            "is_new": False,
        },
    }


async def get_music_data_lxns() -> dict:
    async with _MUSIC_LOCK:
        return await _get_data("MusicDataLxns", URL(MUSIC_LIST_URL), {"notes": "true"})


async def get_music_data() -> list[dict]:
    async with _MUSIC_LOCK:
        raw = await _get_data("MusicDataLxns", URL(MUSIC_LIST_URL), {"notes": "true"})
    return await asyncio.to_thread(_convert_lxns_to_df_songs, raw)


async def get_chart_stats() -> dict:
    async with _CHART_STATS_LOCK:
        data = await _get_data("ChartStats", URL(settings.df_chart_stats_url))
    return data if isinstance(data, dict) else {}


def current_version_title(song_list: list[dict]) -> str:
    latest = (-1, "")
    for song in song_list:
        basic = song.get("basic_info", {})
        number = integer(basic.get("version_number"), -1)
        if number >= latest[0] and basic.get("from"):
            latest = (number, basic["from"])
    return latest[1]


def chart_state(stats: dict, song_id: str, index: int) -> dict:
    charts = stats.get("charts", {})
    states = charts.get(str(song_id), [])
    if index < len(states):
        return states[index]
    return {}


async def get_alias_pairs() -> list[tuple[str, int]]:
    global _ALIASES
    now = time.monotonic()
    if _ALIASES is not None and now - _ALIASES[0] < ALIAS_TTL:
        return _ALIASES[1]
    async with _ALIAS_LOCK:
        now = time.monotonic()
        if _ALIASES is not None and now - _ALIASES[0] < ALIAS_TTL:
            return _ALIASES[1]
        pairs = await _build_alias_pairs()
        _ALIASES = (now, pairs)
        return pairs


async def refresh_aliases() -> None:
    global _ALIASES
    async with _ALIAS_LOCK:
        pairs = await _build_alias_pairs()
        _ALIASES = (time.monotonic(), pairs)


async def _build_alias_pairs() -> list[tuple[str, int]]:
    lxns_data, ycn_data, dxrating_data, music = await asyncio.gather(
        _get_data("Alias/Lxns", URL(ALIAS_LXNS_URL)),
        _get_data("Alias/YuzuChaN", URL(ALIAS_YCN_URL)),
        _get_data("Alias/DXRating", URL(ALIAS_DXRATING_URL)),
        get_music_data_lxns(),
    )
    songs = {
        song.get("title", "").casefold(): song.get("id")
        for song in music.get("songs", [])
        if song.get("title") and song.get("id")
    }
    rows: list[tuple[int, str]] = []

    for item in lxns_data.get("aliases", []):
        song_id = item.get("song_id")
        for alias in item.get("aliases", []):
            if song_id is not None and alias:
                rows.append((int(song_id), alias))

    for item in ycn_data.get("content", []):
        song_id = item.get("SongID")
        aliases = item.get("Alias")
        if song_id is None or not aliases:
            continue
        value = int(song_id)
        if 10000 < value < 100000:
            value %= 10000
        rows.extend((value, alias) for alias in aliases if alias)

    for item in dxrating_data if isinstance(dxrating_data, list) else []:
        title = item.get("song_id")
        alias = item.get("name")
        if title is None or alias is None:
            continue
        song_id = songs.get(str(title).casefold())
        if song_id is not None:
            rows.append((int(song_id), alias))

    pairs: list[tuple[str, int]] = []
    for song_id, alias in rows:
        if alias.casefold() in songs:
            continue
        pairs.append((zhconv.convert(alias, "zh-hans"), song_id))
    return pairs


async def aliases_for_song(song_id: int) -> list[str]:
    pairs = await get_alias_pairs()
    return [alias for alias, value in pairs if value == song_id]


async def fuzzy_alias_ids(name: str) -> list[int]:
    pairs = await get_alias_pairs()
    folded = name.casefold()
    return [song_id for alias, song_id in pairs if folded in alias.casefold()]


async def find_song_ids_by_alias(name: str, song_list: list[dict]) -> list[str]:
    matched = [
        song["id"]
        for song in song_list
        if name.casefold() == song["title"].casefold() or name == song["id"]
    ]
    if matched:
        return matched
    return [str(song_id) for song_id in await fuzzy_alias_ids(name)]


def _check_type(song_info: dict, music_type: str | None) -> bool:
    if not music_type:
        return True
    folded = music_type.casefold()
    if folded == "dx":
        return song_info["type"] == "DX"
    if folded in ("sd", "标", "标准"):
        return song_info["type"] == "SD"
    if music_type == "宴":
        return song_info["basic_info"]["genre"] == "宴会場"
    return False


async def get_info_by_name(
    name: str, music_type: str | None, song_list: list[dict]
) -> dict | set[str] | None:
    rep_ids = await find_song_ids_by_alias(name, song_list)
    if not rep_ids:
        return None
    song_index = {song["id"]: song for song in song_list}
    if music_type or name not in rep_ids:
        for song_id in rep_ids.copy():
            id_int = int(song_id)
            song_info = song_index.get(song_id)
            if song_info is None:
                other_id = (
                    str(id_int + 10000) if id_int < 10000 else str(id_int % 10000)
                )
                song_info = song_index.get(other_id)
                if song_info is None or not _check_type(song_info, music_type):
                    continue
                rep_ids.append(other_id)
                continue
            if not _check_type(song_info, music_type):
                rep_ids.remove(song_id)
                continue
            if song_info["basic_info"]["genre"] == "宴会場":
                continue
            if song_info["type"] == "DX":
                other_id = str(id_int % 10000)
            elif song_info["type"] == "SD":
                other_id = str(id_int + 10000)
            else:
                continue
            if other_id in rep_ids:
                continue
            other_info = song_index.get(other_id)
            if other_info is not None and _check_type(other_info, music_type):
                rep_ids.append(other_id)
        if not rep_ids:
            return None
        if len(rep_ids) > 1:
            output: set[str] = set()
            found: dict | None = None
            for song_id in sorted(rep_ids, key=int):
                song_info = song_index.get(song_id)
                if song_info is None:
                    continue
                found = song_info
                output.add(f"{song_info['id']}：{song_info['title']}")
            if found is None:
                return None
            return output if len(output) > 1 else found
        return song_index.get(rep_ids[0])
    return song_index.get(name)


def music_type_of(raw: str | None) -> tuple[str | None, int]:
    if not raw:
        return None, 0
    value = raw.strip()
    folded = value.casefold()
    if folded in ("1p", "左"):
        return "宴", 0
    if folded in ("2p", "右"):
        return "宴", 1
    if folded == "宴":
        return "宴", 0
    if folded == "dx":
        return "dx", 0
    if folded in ("sd", "标", "标准"):
        return "sd", 0
    return None, 0


def _to_fraction(value: float | str | Fraction) -> Fraction:
    if isinstance(value, Fraction):
        return value
    return Fraction(str(value))


def fractional(value: Any, default: float = 0.0) -> float:
    try:
        if isinstance(value, dict):
            numerator = Fraction(str(value.get("numerator", 0)))
            denominator = Fraction(str(value.get("denominator", 1)))
            return float(numerator / denominator)
        if isinstance(value, bool):
            return float(value)
        if isinstance(value, str) and "/" in value:
            return float(Fraction(value))
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return default


def integer(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def song_type(value: Any, *, rendered: bool = False) -> int:
    if isinstance(value, str):
        key = value.casefold()
        if key in SONG_TYPE_RENDER:
            return SONG_TYPE_RENDER[key]
        if key in ("sd", "standard", "标准"):
            return 0
        if rendered and key.isdigit():
            number = int(key)
            if number in (0, 2, 3):
                return number
    elif rendered and value in (0, 2, 3):
        return int(value)
    number = integer(value, -1)
    if number == 0:
        return 0
    if number == 1:
        return 2
    if number == 2:
        return 3
    return 2


def difficulty_index(value: Any) -> int:
    if isinstance(value, str):
        if value in DIFFICULTY_INDEX:
            return DIFFICULTY_INDEX[value]
        if value.isdigit():
            return min(int(value), 5)
        return 0
    return min(max(integer(value), 0), 5)


def rank_index(value: Any) -> int:
    if isinstance(value, str):
        return RANK_INDEX.get(value.casefold(), 0)
    return min(max(integer(value), 0), 13)


def combo_bits(value: Any) -> int:
    """Normalize a flag ("fc"/"app") or raw bit mask to the renderer index."""
    if isinstance(value, str):
        return COMBO_BITS.get(value.casefold(), 0)
    raw = integer(value)
    if raw & 4:
        return 4 if raw & 1 else 3
    if raw & 2:
        return 2 if raw & 1 else 1
    return 0


def sync_bits(value: Any) -> int:
    """Normalize a flag ("sync"/"fsdp") or raw bit mask to the renderer index."""
    if isinstance(value, str):
        return SYNC_BITS.get(value.casefold(), 0)
    raw = integer(value)
    if raw & 1:
        if raw & 2:
            return 2 + (1 if raw & 4 else 0) + (2 if raw & 8 else 0)
        return 1
    return 0


def jacket_url(song_id: int) -> str:
    return JACKET_URL.format(song_id % 10000)


def icon_url(value: int) -> str:
    return f"https://assets2.lxns.net/maimai/icon/{value}.png"


def plate_url(value: int) -> str:
    return f"https://assets2.lxns.net/maimai/plate/{value}.png"


def frame_url(value: int) -> str:
    return f"https://assets2.lxns.net/maimai/frame/{value}.png"


def dx_rating_rank(rating: int) -> str:
    for limit, name in DX_RATING_RANKS:
        if rating < limit:
            return name
    return "Rainbow"


def resolve_rank_coefficient(achievements: float) -> tuple[int, float, float]:
    """Return (rank, coefficient, old coefficient) for an achievement."""
    if achievements >= 100.5:
        return 13, 0.224, 0.15
    if achievements >= 100.4999:
        return 12, 0.222, 0.14
    if achievements >= 100:
        return 12, 0.216, 0.14
    if achievements >= 99.9999:
        return 11, 0.214, 0.135
    if achievements >= 99.5:
        return 11, 0.211, 0.13
    if achievements >= 99:
        return 10, 0.208, 0.12
    if achievements >= 98.9999:
        return 9, 0.206, 0.11
    if achievements >= 98:
        return 9, 0.203, 0.11
    if achievements >= 97:
        return 8, 0.2, 0.1
    if achievements >= 96.9999:
        return 7, 0.176, 0.094
    if achievements >= 94:
        return 7, 0.168, 0.094
    if achievements >= 90:
        return 6, 0.152, 0.09
    if achievements >= 80:
        return 5, 0.136, 0.08
    if achievements >= 79.9999:
        return 4, 0.128, 0.08
    if achievements >= 75:
        return 4, 0.12, 0.075
    if achievements >= 70:
        return 3, 0.112, 0.07
    if achievements >= 60:
        return 2, 0.096, 0.06
    if achievements >= 50:
        return 1, 0.08, 0.05
    if achievements >= 40:
        return 0, 0.064, 0.04
    if achievements >= 30:
        return 0, 0.048, 0.03
    if achievements >= 20:
        return 0, 0.032, 0.02
    if achievements >= 10:
        return 0, 0.016, 0.01
    return 0, 0.0, 0.0


def truncate_int(value: float) -> int:
    return int(value)


def version_matches(version_title: str, condition: str) -> bool:
    titles = VERSION_MAP.get(condition)
    return titles is not None and version_title in titles


def normalize_record(record: dict, current_title: str = "") -> dict | None:
    flat = (
        "songId" in record
        or "songType" in record
        or ("chart" not in record and ("id" in record or "song_id" in record))
    )
    chart = record.get("chart") or {}
    song = chart.get("song") or {}
    difficulty = difficulty_index(
        record.get("difficulty", record.get("level_index", record.get("levelIndex")))
        if flat
        else chart.get("difficulty")
    )
    if flat:
        song_id = integer(record.get("songId", record.get("song_id", record.get("id"))))
    else:
        song_id = integer(
            song.get("id", record.get("song_id", record.get("id", chart.get("songId"))))
        )
    if not song_id:
        return None
    if "songType" in record:
        kind = song_type(record["songType"], rendered=True)
    else:
        kind = song_type(song.get("type") if song else record.get("type"))
        if "chart" not in record and (
            (kind == 2 and song_id < 100000) or (kind == 3 and song_id > 100000)
        ):
            song_id += 10000
    notes = chart.get("notes") or record.get("notes") or {}
    if isinstance(notes, list):
        counts = [*notes, 0, 0, 0, 0, 0]
        note_counts = [integer(value) for value in counts[:5]]
    else:
        note_counts = [
            integer(notes.get("tap")),
            integer(notes.get("hold")),
            integer(notes.get("slide")),
            integer(notes.get("touch")),
            integer(notes.get("break")),
        ]
    total = integer(
        chart.get("totalDXScore", record.get("totalDXScore")), sum(note_counts) * 3
    )
    version_title = song.get("versionTitle", record.get("versionTitle", ""))
    in_current = record.get("inCurrentVersion")
    if in_current is None:
        in_current = song.get("inCurrentVersion")
    if in_current is None:
        in_current = bool(current_title) and version_title == current_title
    return {
        "difficulty": difficulty,
        "song_id": song_id,
        "song_type": kind,
        "title": record.get("title")
        or record.get("song_name")
        or song.get("title", ""),
        "level": chart.get("level", record.get("level", "")),
        "level_value": fractional(
            chart.get("levelValue", record.get("levelValue", record.get("level_value")))
        ),
        "notes": note_counts,
        "total_dx_score": total,
        "dx_score": integer(record.get("dxScore", record.get("dx_score"))),
        "dx_score_rank": min(
            max(
                integer(
                    record.get(
                        "dxScoreRank",
                        record.get("dx_score_rank", record.get("dx_star")),
                    )
                ),
                0,
            ),
            5,
        ),
        "rank": rank_index(record.get("rank", record.get("rate"))),
        "achievements": fractional(record.get("achievements")),
        "combo": combo_bits(
            record.get("comboFlag", record.get("combo_flag", record.get("fc")))
        ),
        "sync": sync_bits(
            record.get("syncFlag", record.get("sync_flag", record.get("fs")))
        ),
        "dx_rating": integer(record.get("dxRating", record.get("dx_rating"))),
        "extra": fractional(record.get("extraInfo", record.get("extra_info"))),
        "version_title": version_title,
        "in_current_version": bool(in_current),
        "jacket_url": song.get("jacketUrl")
        or record.get("jacketUrl")
        or jacket_url(song_id),
        "utage": kind == 3 or difficulty == 5,
    }


def _static_song(
    song_id: int, song_type: int, song_index: dict[str, dict]
) -> tuple[dict | None, str | None]:
    expected = "SD" if song_type == 0 else "DX"
    candidates = [str(song_id)]
    if song_type == 2 and song_id < 100000:
        candidates.append(str(song_id + 10000))
    elif song_type == 3 and song_id > 100000:
        candidates.append(str(song_id - 10000))
    for candidate in candidates:
        song = song_index.get(candidate)
        if song is None:
            continue
        if song_type == 3:
            if song.get("basic_info", {}).get("genre") == "宴会場":
                return song, candidate
        elif song.get("type") == expected:
            return song, candidate
    return None, None


def _enrich_record(
    record: dict, song_index: dict[str, dict], current_title: str
) -> None:
    if record["version_title"]:
        return
    song, lookup_id = _static_song(record["song_id"], record["song_type"], song_index)
    if song is None or lookup_id is None:
        return
    basic = song.get("basic_info", {})
    index = record["difficulty"]
    charts = song.get("charts", [])
    chart = charts[index] if index < len(charts) else {}
    ds = song.get("ds", [])
    record["title"] = record["title"] or song.get("title", "")
    record["level"] = record["level"] or chart.get("level", "")
    if not record["level_value"] and index < len(ds):
        record["level_value"] = fractional(ds[index])
    if not any(record["notes"]):
        notes = chart.get("notes") or []
        record["notes"] = [integer(value) for value in notes][:5]
        record["notes"] += [0] * (5 - len(record["notes"]))
    if not record["total_dx_score"]:
        record["total_dx_score"] = sum(record["notes"]) * 3
    record["version_title"] = basic.get("from", "")
    record["jacket_url"] = song.get("jacketUrl") or jacket_url(int(lookup_id))
    record["in_current_version"] = (
        bool(current_title) and record["version_title"] == current_title
    )


def _has_current_version(record: dict) -> bool:
    if "inCurrentVersion" in record:
        return True
    song = (record.get("chart") or {}).get("song") or {}
    return "inCurrentVersion" in song


async def normalize_records(records: list[dict]) -> list[dict]:
    current_title = ""
    song_index: dict[str, dict] = {}
    if any(not _has_current_version(item) for item in records):
        song_list = await get_music_data()
        current_title = current_version_title(song_list)
        song_index = {str(song["id"]): song for song in song_list}
    result = []
    for record in records:
        normalized = normalize_record(record, current_title)
        if normalized is None:
            continue
        if song_index:
            _enrich_record(normalized, song_index, current_title)
        result.append(normalized)
    return result


def record_card(record: dict, tags: list[str], sn: int) -> dict:
    return {
        "difficulty": record["difficulty"],
        "songId": record["song_id"],
        "songType": record["song_type"],
        "title": record["title"],
        "levelValue": record["level_value"],
        "totalDXScore": record["total_dx_score"],
        "dxScore": record["dx_score"],
        "dxScoreRank": record["dx_score_rank"],
        "rank": record["rank"],
        "achievements": record["achievements"],
        "comboFlag": record["combo"],
        "syncFlag": record["sync"],
        "dxRating": record["dx_rating"],
        "extraInfo": record["extra"],
        "tags": list(tags),
        "sn": sn,
        "jacketUrl": record["jacket_url"],
    }


def _enum_string(value: Any, names: list[str], default: str = "") -> str:
    if isinstance(value, str):
        if value.isdigit():
            index = integer(value)
            return names[index] if index < len(names) else default
        return value[:1].upper() + value[1:] if value else default
    index = integer(value)
    return names[index] if index < len(names) else default


def page_user(user: dict) -> dict:
    if isinstance(user.get("user"), dict):
        user = user["user"]
    rating = integer(user.get("dxRating", user.get("dx_rating")))
    raw_rank = user.get("ratingRank", user.get("rating_rank"))
    if raw_rank is None:
        rating_rank = dx_rating_rank(rating)
    else:
        rating_rank = _enum_string(raw_rank, DX_RATING_NAMES, "White")
    icon = integer(user.get("iconId", user.get("icon_id")))
    plate = integer(user.get("plateId", user.get("plate_id")))
    frame = integer(user.get("frameId", user.get("frame_id")))
    prober = str(user.get("prober", "Lxns"))
    prober = "DivingFish" if "diving" in prober.casefold() else "Lxns"
    color = _enum_string(
        user.get("titleColor", user.get("title_color")), list(TITLE_COLORS), "Normal"
    )
    if color.casefold() not in {name.casefold() for name in TITLE_COLORS}:
        color = "Normal"
    return {
        "name": str(user.get("name") or "未知玩家"),
        "dxRating": rating,
        "ratingRank": rating_rank,
        "titleColor": color,
        "title": str(user.get("title") or ""),
        "gradeRank": _enum_string(
            user.get("gradeRank", user.get("grade_rank")), GRADE_RANKS, "Beginner"
        ),
        "classRank": _enum_string(
            user.get("classRank", user.get("class_rank")), CLASS_RANKS, "B5"
        ),
        "iconId": icon,
        "plateId": plate,
        "frameId": frame,
        "iconUrl": user.get("iconUrl") or icon_url(icon),
        "plateUrl": user.get("plateUrl") or plate_url(plate),
        "frameUrl": user.get("frameUrl") or frame_url(frame),
        "prober": prober,
        "mayMasked": bool(user.get("mayMasked", user.get("may_masked", False))),
    }


def extract_bests(payload: dict) -> tuple[list[dict], list[dict]]:
    if isinstance(payload.get("data"), dict):
        payload = payload["data"]
    ever = payload.get("everRecords")
    if ever is None:
        ever = payload.get("ever", payload.get("standard", []))
    current = payload.get("currentRecords")
    if current is None:
        current = payload.get("current", payload.get("dx", []))
    return list(ever or []), list(current or [])


def extract_records(payload: Any) -> list[dict]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        if "chart" in payload or "songId" in payload or "id" in payload:
            return [payload]
        for key in ("records", "scores", "data"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                nested = extract_records(value)
                if nested:
                    return nested
    return []


def song_base(song: dict) -> dict:
    song_id = integer(song.get("id"))
    if song.get("basic_info", {}).get("genre") == "宴会場":
        song_kind = 3
    elif song.get("type") == "SD":
        song_kind = 0
    else:
        song_kind = 2
    return {
        "songId": song_id,
        "title": song.get("title", ""),
        "artist": song.get("basic_info", {}).get("artist", ""),
        "bpm": integer(song.get("basic_info", {}).get("bpm")),
        "genre": song.get("basic_info", {}).get("genre", ""),
        "type": song_kind,
        "versionTitle": song.get("basic_info", {}).get("from", ""),
        "jacketUrl": jacket_url(song_id),
    }


def chart_entry(song: dict, index: int, stats: dict, *, theory: bool = False) -> dict:
    chart = song.get("charts", [{}])[index]
    ds = song.get("ds", [])
    level_value = fractional(ds[index] if index < len(ds) else 0)
    fit = fractional(
        chart_state(stats, song.get("id", ""), index).get("fit_diff", level_value)
    )
    notes = chart.get("notes") or [0, 0, 0, 0, 0]
    if len(notes) < 5:
        notes.insert(3, 0)
    entry = {
        "difficulty": index,
        "level": chart.get("level", ""),
        "levelValue": level_value,
        "fitRating": fit,
        "notes": {
            "tap": integer(notes[0]),
            "hold": integer(notes[1]),
            "slide": integer(notes[2]),
            "touch": integer(notes[3]),
            "break": integer(notes[4]),
        },
        "charter": chart.get("charter", ""),
    }
    if theory:
        entry.pop("fitRating")
    return entry


def chart_sheet_data(song: dict, index: int, stats: dict, *, utage: bool) -> dict:
    return {
        "song": song_base(song),
        "index": index,
        "utage": utage,
        "charts": [
            chart_entry(song, i, stats) for i in range(len(song.get("charts", [])))
        ],
    }


def theory_sheet_data(song: dict, index: int, stats: dict, *, utage: bool) -> dict:
    return {
        "song": song_base(song),
        "index": index,
        "utage": utage,
        "charts": [
            chart_entry(song, i, stats, theory=True)
            for i in range(len(song.get("charts", [])))
        ],
    }


def record_sheet_data(
    song: dict,
    index: int,
    stats: dict,
    records: list[dict],
    *,
    utage: bool,
) -> dict:
    by_level: dict[int, dict] = {}
    if utage:
        for level, record in enumerate(records[: len(song.get("charts", []))]):
            by_level[level] = record
    else:
        for record in records:
            level = difficulty_index(
                record.get("difficulty", record.get("level_index"))
            )
            by_level.setdefault(level, record)
    charts = []
    for i in range(len(song.get("charts", []))):
        entry = chart_entry(song, i, stats)
        record = by_level.get(i)
        if record is not None:
            entry["achievements"] = fractional(record.get("achievements"))
            entry["rank"] = rank_index(record.get("rank"))
            if "combo" in record:
                entry["comboFlag"] = integer(record["combo"])
            else:
                entry["comboFlag"] = combo_bits(
                    record.get("comboFlag", record.get("combo_flag", record.get("fc")))
                )
            if "sync" in record:
                entry["syncFlag"] = integer(record["sync"])
            else:
                entry["syncFlag"] = sync_bits(
                    record.get("syncFlag", record.get("sync_flag", record.get("fs")))
                )
            entry["chartRating"] = integer(
                record.get("dxRating", record.get("dx_rating", record.get("ra")))
            )
        charts.append(entry)
    return {
        "song": song_base(song),
        "index": index,
        "utage": utage,
        "charts": charts,
    }


def _image_size(path: Path) -> tuple[int, int]:
    from PIL import Image as PILImage

    with PILImage.open(path) as image:
        return image.size


async def send_sticker(ctx: Ctx, caption: str, filename: str) -> None:
    path = _REACTIONS / filename
    if not await asyncio.to_thread(path.is_file):
        await ctx.send.text(caption)
        return
    try:
        url = await static_image_url(path)
    except MediaUnavailable:
        await ctx.send.text(caption)
        return
    width, height = scaled_size(*await asyncio.to_thread(_image_size, path))
    await ctx.send.send(
        markdown=(
            f"{escape_markdown(caption)}\r\n{image_line('表情', url, width, height)}"
        )
    )


async def render_media(
    ctx: Ctx,
    template: str,
    data: dict,
    alt: str,
    summary: list[str],
    *,
    at_sender: bool = True,
) -> None:
    from dxkuma_bot.adapters.http.renderer import render_client

    try:
        rendered = await render_client.render(template, data, scene=ctx.scene)
    except Exception:
        lines = [*summary, "", "渲染失败啦，稍后再试试吧~"]
        await ctx.send.send(
            markdown=escape_markdown("\r\n".join(lines)), at_sender=at_sender
        )
        return
    await ctx.send.send_image(rendered.content, at_sender=at_sender)


async def render_inline(
    ctx: Ctx,
    template: str,
    data: dict,
    alt: str,
    summary: list[str],
) -> None:
    from dxkuma_bot.adapters.http.renderer import render_client

    try:
        rendered = await render_client.render(template, data, scene=ctx.scene)
        body = await inline_image(rendered.content, alt)
    except Exception:
        lines = [*summary, "", "渲染失败啦，稍后再试试吧~"]
        await ctx.send.send(markdown=escape_markdown("\r\n".join(lines)))
        return
    await ctx.send.send(markdown=body)
