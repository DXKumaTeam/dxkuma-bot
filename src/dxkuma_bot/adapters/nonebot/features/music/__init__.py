"""乐曲工具：谱面信息、随机谱面、单曲成绩、理论值、点歌与别名。"""

from __future__ import annotations

import contextlib
import random
import re
from fractions import Fraction
from typing import Any

from nonebot import get_driver
from nonebot_plugin_apscheduler import scheduler
from sqlalchemy import select

from dxkuma_bot.adapters.db.models import SongAlias
from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.http import maimai_data
from dxkuma_bot.adapters.http.lemonkuma import ConsentRequired, LemonError, lemon_client
from dxkuma_bot.adapters.nonebot.send import escape_markdown, image_line, link_button
from dxkuma_bot.application import commands
from dxkuma_bot.application.registry import Entry, Param
from dxkuma_bot.config import settings

BIND_HINT = "你还没有绑定查分器呢，可以试试发送“dlx 绑定”进行绑定mai~"
DATA_ERROR = "（数据源出了点问题）"
NOT_FOUND = "迪拉熊没有找到这首乐曲mai~"
CANDIDATES = "迪拉熊找到了这些乐曲——"
NOT_BOUND_SELF = "你还没有绑定落雪查分器呢，可以试试发送“绑定落雪[令牌]”进行绑定mai~"

SONG_ERROR = "rec/info后面要接上你想查询的歌曲名字mai~"
CHART_SONG_ERROR = "chart/id后面要接上你想查询的歌曲名字mai~"
ALIAS_SONG_ERROR = "alias/查看别名后面要接上你想查询的歌曲名字mai~"
ACHV_SONG_ERROR = "achv/分数表后面要接上你想查询的歌曲名字mai~"


def _to_fraction(value: float | str | Fraction) -> Fraction:
    if isinstance(value, Fraction):
        return value
    return Fraction(str(value))


def _parse_randsong_level(raw: str) -> tuple[int | None, str | Fraction, str]:
    match = re.search(r"([绿黄红紫白])?\s*((?:\d+)(?:\.\d|\+)?)", raw)
    assert match is not None
    level_label = match.group(1)
    level_index = "绿黄红紫白".index(level_label) if level_label else None
    level_str = match.group(2)
    s_type = "ds" if "." in level_str else "level"
    level: str | Fraction = _to_fraction(level_str) if s_type == "ds" else level_str
    return level_index, level, s_type


def _parse_achv_qualifier(raw: str) -> tuple[int, bool, bool, str | None]:
    match = re.match(
        r"(?:([绿黄红紫白])\s*(?:(dx|sd|标准?)\s*)?|([左右]|[12]p))",
        raw,
        re.IGNORECASE,
    )
    assert match is not None
    diff, music_type, side = match.group(1), match.group(2), match.group(3)
    has_diff = diff is not None
    has_side = side is not None
    type_index = "绿黄红紫白".index(diff) if has_diff else 0
    if has_diff:
        pass
    else:
        music_type = "宴"
    if has_side:
        if side.casefold() in ("1p", "2p"):
            type_index = ("1p", "2p").index(side.casefold())
        elif side in "左右":
            type_index = "左右".index(side)
    return type_index, has_diff, has_side, music_type


CHARTINFO_ENTRY = Entry(
    id="maimai.music.chartinfo",
    title="谱面信息",
    aliases=(r"(?i:chart|id)",),
    bypass_prefix=True,
    panel=True,
    panel_text="chart",
    params=(
        Param(
            "music_type",
            r"(?i:\s*(?:dx|sd|标准?|[左右宴]|[12]p))",
            required=False,
        ),
        Param("song", r"\s*[^\r\n]{1,256}", error=CHART_SONG_ERROR),
    ),
)
CHARTWHAT_ENTRY = Entry(
    id="maimai.music.chartwhat",
    title="是什么歌",
    aliases=(r"(?:)",),
    bypass_prefix=True,
    params=(
        Param(
            "music_type",
            r"(?i:\s*(?:dx|sd|标(?:准)?|宴))",
            required=False,
        ),
        Param("song", r"\s*[^\r\n]{1,256}?(?=是什么歌)", error=CHART_SONG_ERROR),
        Param("tail", r"\s*是什么歌？?", error=CHART_SONG_ERROR),
    ),
)
RECORDINFO_ENTRY = Entry(
    id="maimai.music.recordinfo",
    title="单曲成绩",
    aliases=(r"(?i:rec|info)",),
    params=(
        Param("music_type", r"(?i:\s*(?:dx|sd|标(?:准)?))", required=False),
        Param("song", r"\s*[^\r\n]{1,256}", error=SONG_ERROR),
    ),
)
ACHVINFO_ENTRY = Entry(
    id="maimai.music.achvinfo",
    title="理论值表",
    aliases=(r"(?i:achv|分数表格?)",),
    bypass_prefix=True,
    params=(
        Param(
            "qualifier",
            r"(?i:\s*(?:[绿黄红紫白]\s*(?:(?:dx|sd|标准?)\s*)?|(?:[左右]|[12]p)\s*))",
            required=False,
        ),
        Param("song", r"\s*[^\r\n]{1,256}", error=ACHV_SONG_ERROR),
    ),
)
SONGREQ_ENTRY = Entry(
    id="maimai.music.songreq",
    title="点歌",
    aliases=(r"(?i:req|点歌)",),
    panel=True,
    panel_text="req",
    params=(
        Param(
            "song",
            r"\s*[^\r\n]{1,256}",
            error="req/点歌后面要接上你想点的歌曲名字mai~",
        ),
    ),
)
RANDSONG_ENTRY = Entry(
    id="maimai.music.randsong",
    title="随机谱面",
    aliases=(r"(?i:rand|随[歌个首张])",),
    bypass_prefix=True,
    panel=True,
    panel_text="rand",
    params=(
        Param(
            "level",
            r"\s*[绿黄红紫白]?\s*\d+(?:\.\d|\+)?",
            error="rand后面要接上你想抽的难度色和数字色号，比如「rand紫12」mai~",
        ),
    ),
)
MAIWHAT_ENTRY = Entry(
    id="maimai.music.maiwhat",
    title="今日舞萌",
    aliases=(r"(?i:mai什么|(?:随机|今日)舞萌)",),
    bypass_prefix=True,
    panel=True,
    panel_text="mai什么",
)
ALIAS_ENTRY = Entry(
    id="maimai.music.alias",
    title="查看别名",
    aliases=(r"(?i:alias|查看?别[名称])",),
    bypass_prefix=True,
    params=(Param("song", r"\s*[^\r\n]{1,256}", error=ALIAS_SONG_ERROR),),
)
ALIAS_WHAT_ENTRY = Entry(
    id="maimai.music.aliaswhat",
    title="有什么别名",
    aliases=(r"(?:)",),
    bypass_prefix=True,
    params=(
        Param(
            "song",
            r"\s*[^\r\n]{1,256}?(?=有(?:什么|哪些)别[名称])",
            error=ALIAS_SONG_ERROR,
        ),
        Param("tail", r"\s*有(?:什么|哪些)别[名称]？?", error=ALIAS_SONG_ERROR),
    ),
)


async def _resolve(ctx: Any, found: dict | set[str] | None) -> dict | None:
    if isinstance(found, set):
        await ctx.send.text(CANDIDATES + "\r\n\r\n" + "\r\n\r\n".join(sorted(found)))
        return None
    if found is None:
        await maimai_data.send_sticker(ctx, NOT_FOUND, "struggle.png")
    return found


async def _lookup(ctx: Any, name: str, music_type: str | None) -> dict | None:
    song_list = await maimai_data.get_music_data()
    found = await maimai_data.get_info_by_name(name, music_type, song_list)
    return await _resolve(ctx, found)


def _summary(song: dict) -> list[str]:
    return [
        f"{song['id']}：{song['title']}",
        f"{song['basic_info'].get('artist', '')} / "
        + f"BPM {song['basic_info'].get('bpm', 0)}",
    ]


async def _send_chart(ctx: Any, song: dict, index: int) -> None:
    stats = await maimai_data.get_chart_stats()
    utage = song.get("basic_info", {}).get("genre") == "宴会場"
    data = maimai_data.chart_sheet_data(song, index, stats, utage=utage)
    await maimai_data.render_media(
        ctx,
        "chart-sheet",
        data,
        f"{song['id']}：{song['title']}",
        _summary(song),
        at_sender=False,
    )


async def _chartinfo(ctx: Any, music_type_raw: str | None, song_name: str) -> None:
    music_type, side_index = maimai_data.music_type_of(music_type_raw)
    song = await _lookup(ctx, song_name, music_type)
    if song is None:
        return
    if song["basic_info"]["genre"] == "宴会場":
        chart_count = len(song["charts"])
        if music_type == "宴" and chart_count < 2:
            await maimai_data.send_sticker(ctx, NOT_FOUND, "struggle.png")
            return
        if music_type is None and chart_count > 1:
            await maimai_data.send_sticker(
                ctx,
                "你没有告诉迪拉熊是哪一边的谱面mai~试着在指令里加上“1p”或“2p”吧~",
                "struggle.png",
            )
            return
        await _send_chart(ctx, song, side_index)
    else:
        await _send_chart(ctx, song, 0)


@commands.command(CHARTINFO_ENTRY)
async def _chartinfo_command(ctx: Any, params: dict[str, str]) -> None:
    await _chartinfo(ctx, params.get("music_type"), params["song"])


@commands.command(CHARTWHAT_ENTRY)
async def _chartwhat_command(ctx: Any, params: dict[str, str]) -> None:
    await _chartinfo(ctx, params.get("music_type"), params["song"])


def _record_ids(song_id: int) -> list[int]:
    if song_id > 100000:
        return [song_id, song_id + 10000]
    if song_id >= 10000:
        return [song_id, song_id - 10000]
    return [song_id]


def _lemon_song_type(song: dict) -> str:
    if song.get("basic_info", {}).get("genre") == "宴会場":
        return "utage"
    return "standard" if song.get("type") == "SD" else "dx"


@commands.command(RECORDINFO_ENTRY)
async def _recordinfo(ctx: Any, params: dict[str, str]) -> None:
    song = await _lookup(ctx, params["song"], params.get("music_type"))
    if song is None:
        return
    async with session_scope() as db:
        from dxkuma_bot.adapters.db import repo

        ref = await repo.subject_ref_for(db, ctx.user_id)
    if ref is None:
        await maimai_data.send_sticker(ctx, BIND_HINT, "struggle.png")
        return
    payload = None
    last: LemonError | None = None
    song_type = _lemon_song_type(song)
    for song_id in _record_ids(int(song["id"])):
        try:
            payload = await lemon_client.record(ref, song_id, song_type)
        except ConsentRequired:
            await maimai_data.send_sticker(ctx, BIND_HINT, "struggle.png")
            return
        except LemonError as exc:
            last = exc
            if exc.code in ("NOT_FOUND", "AMBIGUOUS_SONG"):
                continue
            if exc.code in ("UNAUTHENTICATED", "MASKED"):
                break
            await maimai_data.send_sticker(ctx, DATA_ERROR, "awkward.png")
            return
        except Exception:
            await maimai_data.send_sticker(ctx, DATA_ERROR, "awkward.png")
            return
        break
    if payload is None:
        if last is not None and last.code in ("NOT_FOUND", "UNAUTHENTICATED"):
            await maimai_data.send_sticker(
                ctx, "迪拉熊没有在查分器上找到你的信息mai~", "struggle.png"
            )
        else:
            await maimai_data.send_sticker(ctx, DATA_ERROR, "awkward.png")
        return
    records = maimai_data.extract_records(payload)
    if not records:
        await maimai_data.send_sticker(
            ctx, "迪拉熊没有在查分器上找到你在这首乐曲上的成绩mai~", "struggle.png"
        )
        return
    records = await maimai_data.normalize_records(records)
    stats = await maimai_data.get_chart_stats()
    utage = song["basic_info"]["genre"] == "宴会場"
    index = 0
    data = maimai_data.record_sheet_data(song, index, stats, records, utage=utage)
    await maimai_data.render_media(
        ctx, "record-sheet", data, f"{song['id']}：{song['title']}", _summary(song)
    )


@commands.command(ACHVINFO_ENTRY)
async def _achvinfo(ctx: Any, params: dict[str, str]) -> None:
    qualifier = params.get("qualifier")
    type_index, has_diff, has_side, music_type = (
        _parse_achv_qualifier(qualifier) if qualifier else (0, False, False, "宴")
    )
    song = await _lookup(ctx, params["song"], music_type)
    if song is None:
        return
    if has_diff and song["basic_info"]["genre"] == "宴会場":
        await maimai_data.send_sticker(ctx, NOT_FOUND, "struggle.png")
        return
    chart_count = len(song["charts"])
    if chart_count <= type_index or (has_side and chart_count < 2):
        await maimai_data.send_sticker(ctx, NOT_FOUND, "struggle.png")
        return
    if not has_diff and not has_side and chart_count > 1:
        await maimai_data.send_sticker(
            ctx,
            "你没有告诉迪拉熊是哪一边的谱面mai~试着在指令里加上“1p”或“2p”吧~",
            "struggle.png",
        )
        return
    stats = await maimai_data.get_chart_stats()
    utage = song["basic_info"]["genre"] == "宴会場"
    data = maimai_data.theory_sheet_data(song, type_index, stats, utage=utage)
    await maimai_data.render_media(
        ctx, "theory-sheet", data, f"{song['id']}：{song['title']}", _summary(song)
    )


@commands.command(SONGREQ_ENTRY)
async def _songreq(ctx: Any, params: dict[str, str]) -> None:
    song = await _lookup(ctx, params["song"], None)
    if song is None:
        return
    song_id = int(song["id"]) % 10000
    title = song["title"]
    artist = song["basic_info"].get("artist", "")
    jacket = maimai_data.jacket_url(int(song["id"]))
    page = f"https://maimai.lxns.net/songs?game=maimai&song_id={song_id}"
    body = "\r\n".join(
        [
            escape_markdown(title),
            escape_markdown(artist),
            image_line("封面", jacket, 200, 200),
        ]
    )
    await ctx.send.send(
        markdown=body,
        keyboard_rows=[[link_button("查看乐曲信息", page)]],
    )


@commands.command(RANDSONG_ENTRY)
async def _randsong(ctx: Any, params: dict[str, str]) -> None:
    level_index, level, s_type = _parse_randsong_level(params["level"])
    song_list = await maimai_data.get_music_data()
    candidates = []
    for song in song_list:
        if song["basic_info"]["genre"] == "宴会場":
            continue
        values = song[s_type]
        if level_index is not None:
            if len(values) <= level_index:
                continue
            target = (
                _to_fraction(values[level_index])
                if s_type == "ds"
                else values[level_index]
            )
            if level == target:
                candidates.append(song)
        elif (
            any(_to_fraction(item) == level for item in values)
            if s_type == "ds"
            else level in values
        ):
            candidates.append(song)
    if not candidates:
        await maimai_data.send_sticker(ctx, NOT_FOUND, "struggle.png")
        return
    song = random.choice(candidates)
    await _send_chart(ctx, song, 0)


@commands.command(MAIWHAT_ENTRY)
async def _maiwhat(ctx: Any, params: dict[str, str]) -> None:
    song_list = await maimai_data.get_music_data()
    song = random.choice(song_list)
    index = 0
    await _send_chart(ctx, song, index)


@commands.command(ALIAS_ENTRY)
async def _alias(ctx: Any, params: dict[str, str]) -> None:
    song = await _lookup(ctx, params["song"], None)
    if song is None:
        return
    song_id = int(song["id"])
    if 10000 < song_id < 100000:
        song_id %= 10000
    aliases = set(await maimai_data.aliases_for_song(song_id))
    async with session_scope() as db:
        rows = await db.scalars(
            select(SongAlias.alias).where(SongAlias.song_id == song_id)
        )
        aliases.update(rows)
    aliases.add(song["id"])
    await ctx.send.text(
        "迪拉熊找到了这些别名——\r\n\r\n" + "\r\n\r\n".join(sorted(aliases))
    )


@commands.command(ALIAS_WHAT_ENTRY)
async def _alias_what(ctx: Any, params: dict[str, str]) -> None:
    await _alias(ctx, params)


@get_driver().on_startup
async def _aliases_startup() -> None:
    scheduler.add_job(
        maimai_data.refresh_aliases,
        trigger="cron",
        hour=4,
        minute=0,
        id="maimai.aliases.daily",
        replace_existing=True,
        timezone=settings.timezone,
    )
    with contextlib.suppress(Exception):
        await maimai_data.refresh_aliases()
