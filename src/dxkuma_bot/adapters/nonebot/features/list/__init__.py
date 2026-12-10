"""成绩表（分页列表与筛选）。"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from dxkuma_bot.adapters.db import repo
from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.http import maimai_data
from dxkuma_bot.adapters.http.lemonkuma import ConsentRequired, LemonError, lemon_client
from dxkuma_bot.application import commands
from dxkuma_bot.application.registry import Entry, Param
from dxkuma_bot.config import settings

BIND_HINT = "你还没有绑定查分器呢，可以试试发送“dlx 绑定”进行绑定mai~"
DATA_ERROR = "（数据源出了点问题）"
OUT_OF_RANGE = "你的成绩表没有这么多页mai~"
MASK_MUTEX = frozenset({"lock", "sun"})
PAGE_SIZE = 55


def _clamp_page(raw: str | None) -> int:
    if not raw:
        return 1
    page = int(raw)
    return page if page > 0 else 1


def _parse_stars(raw: str) -> list[int]:
    return [int(char) for char in raw if char.isdigit()]


def _privacy() -> str:
    return "你在查分器启用了隐私，或者没有同意查分器的用户协议mai~"


async def _api(ctx: Any, awaitable: Any) -> Any | None:
    try:
        return await awaitable
    except ConsentRequired:
        await maimai_data.send_sticker(ctx, BIND_HINT, "struggle.png")
    except LemonError as exc:
        if exc.code == "MASKED":
            await maimai_data.send_sticker(ctx, _privacy(), "struggle.png")
        elif exc.code == "NOT_FOUND":
            await maimai_data.send_sticker(
                ctx, "迪拉熊没有找到你的信息mai~", "struggle.png"
            )
        else:
            await maimai_data.send_sticker(ctx, DATA_ERROR, "awkward.png")
    except Exception:
        await maimai_data.send_sticker(ctx, DATA_ERROR, "awkward.png")
    return None


COMPLIST_ENTRY = Entry(
    id="maimai.list.full",
    title="成绩表",
    aliases=(r"(?i:list|成绩(?:表|列表|表格))",),
    bypass_prefix=True,
    panel=True,
    panel_text="list",
    params=(
        Param(
            "level",
            r"(?i:\s*(?:\d+\+?|[真超檄橙晓桃樱紫堇白雪辉舞熊华爽煌宙星祭祝双宴镜彩霸]))",
            error="list后面要接上你想查的等级或版本，比如「list13」mai~",
        ),
        Param("page", r"\s*\d+", required=False),
    ),
)
SUNNLIST_ENTRY = Entry(
    id="maimai.list.sun",
    title="寸止表",
    aliases=(r"(?i:(?:sunn?|cun|[寸🤏])(?:list|表|列表|表格))",),
    bypass_prefix=True,
    params=(Param("page", r"\s*\d+", required=False),),
)
LOCKLIST_ENTRY = Entry(
    id="maimai.list.lock",
    title="锁血表",
    aliases=(r"(?i:(?:suo|[锁🔒])(?:list|表|列表|表格))",),
    bypass_prefix=True,
    params=(Param("page", r"\s*\d+", required=False),),
)
STARLIST_ENTRY = Entry(
    id="maimai.list.star",
    title="星星表",
    aliases=(r"(?i:xx(?:list|表|列表|表格))",),
    bypass_prefix=True,
    params=(
        Param(
            "dx_star_count",
            r"(?i:\s*(?>[0-5]+))",
            error=(
                "xx表后面要接上你想查的星星难度数字（0-5），"
                "比如「xx表012」mai~"
            ),
        ),
        Param("page", r"\s*\d+", required=False),
    ),
)
RANKLIST_ENTRY = Entry(
    id="maimai.list.rank",
    title="评级表",
    aliases=(r"(?i:ra(?:list|表|列表|表格))",),
    bypass_prefix=True,
    params=(
        Param(
            "rate_rules",
            r"(?i:(?>(?:\s*(?:s{1,3}(?:p|\+)?|a{1,3}|b{1,3}|[cd]))+))",
            error=(
                "ra表后面要接上你想查的评级（sss/s/a/b/c/d），"
                "比如「ra表sss」mai~"
            ),
        ),
        Param("page", r"\s*\d+", required=False),
    ),
)
APLIST_ENTRY = Entry(
    id="maimai.list.ap",
    title="AP 表",
    aliases=(r"(?i:ap(?:list|表|列表|表格))",),
    bypass_prefix=True,
    params=(Param("page", r"\s*\d+", required=False),),
)
FCLIST_ENTRY = Entry(
    id="maimai.list.fc",
    title="FC 表",
    aliases=(r"(?i:fc(?:list|表|列表|表格))",),
    bypass_prefix=True,
    params=(Param("page", r"\s*\d+", required=False),),
)


def _combo_ok(record: dict, condition: str) -> bool:
    if condition.casefold() == "allperfect":
        return record["combo"] in (3, 4)
    if condition.casefold() == "fullcombo":
        return record["combo"] >= 1
    return True


def _lock_span(record: dict) -> tuple[float, float]:
    notes = record["notes"]
    total = (notes[0] + notes[3] + notes[1] * 2 + notes[2] * 3 + notes[4] * 5) * 5
    score_bound = (1 - (total - 1) / total) * 100 if total else 0
    break_bound = 1 / notes[4] / 2 if notes[4] > 0 else 101
    return score_bound, break_bound


def _filter_records(
    records: list[dict], tags: set[str], condition: str | None
) -> list[dict]:
    result = records
    if "combo" in tags and condition is not None:
        result = [item for item in result if _combo_ok(item, condition)]
    if "rank" in tags and condition:
        ranks = {maimai_data.rank_index(item) for item in json.loads(condition)}
        result = [item for item in result if item["rank"] in ranks]
    if "dx_star" in tags and condition:
        stars = set(json.loads(condition))
        result = [item for item in result if item["dx_score_rank"] in stars]
    if "level" in tags and condition is not None:
        result = [item for item in result if item["level"] == condition]
    if "version" in tags and condition:
        version = json.loads(condition).get("version", "")
        result = [
            item
            for item in result
            if maimai_data.version_matches(item["version_title"], version)
        ]
    if "lock" in tags:
        kept = []
        for item in result:
            score_bound, break_bound = _lock_span(item)
            minimum = min(score_bound, break_bound)
            floor = maimai_data.RATING_FACTORS[item["rank"]]
            if floor <= item["achievements"] < floor + minimum:
                kept.append(item)
        result = kept
    if "sun" in tags:
        kept = []
        for item in result:
            score_bound, break_bound = _lock_span(item)
            minimum = min(score_bound, break_bound)
            ceiling = maimai_data.RATING_FACTORS[item["rank"] + 1]
            if ceiling - minimum <= item["achievements"] < ceiling:
                kept.append(item)
        result = kept
    return result


def _counter(
    song: dict, chart: dict, tags: set[str], condition: str | None
) -> bool:
    if "level" in tags:
        return chart.get("level") == condition
    if "version" in tags and condition:
        version = json.loads(condition).get("version", "")
        return maimai_data.version_matches(
            song.get("basic_info", {}).get("from", ""), version
        )
    return True


def _counts(records: list[dict]) -> tuple[list[int], list[int]]:
    rank_counts = [0] * 7
    thresholds = (13, 12, 11, 10, 9, 8, 5)
    for record in records:
        for index, threshold in enumerate(thresholds):
            if record["rank"] >= threshold:
                rank_counts[index] += 1
    combo_counts = [0] * 7
    for record in records:
        if record["combo"] >= 4:
            combo_counts[0] += 1
        if record["combo"] >= 3:
            combo_counts[1] += 1
        if record["combo"] >= 2:
            combo_counts[2] += 1
        if record["combo"] >= 1:
            combo_counts[3] += 1
        if record["sync"] >= 5:
            combo_counts[4] += 1
        if record["sync"] >= 4:
            combo_counts[5] += 1
        if record["sync"] >= 3:
            combo_counts[6] += 1
    return rank_counts, combo_counts


def _summary(
    user: dict, page: int, total_pages: int, records: list[dict]
) -> list[str]:
    lines = [f"{user['name']} 的成绩表（{page}/{total_pages}）"]
    for record in records[:10]:
        diff = maimai_data.INDEX_DIFFICULTY[record["difficulty"]]
        lines.append(
            f"{record['title']} [{diff}] "
            f"{record['achievements']:.4f} (+{record['dx_rating']})"
        )
    return lines


async def _run(
    ctx: Any,
    tags: list[str],
    condition: str | None,
    raw_page: str | None,
) -> None:
    async with session_scope() as db:
        ref = await repo.subject_ref_for(db, ctx.user_id)
    if ref is None:
        await maimai_data.send_sticker(ctx, BIND_HINT, "struggle.png")
        return
    profile = await _api(ctx, lemon_client.profile(ref))
    if profile is None:
        return
    user = maimai_data.page_user(profile)
    if user["mayMasked"] and MASK_MUTEX & set(tags):
        await maimai_data.send_sticker(ctx, _privacy(), "struggle.png")
        return

    payload = await _api(ctx, lemon_client.all_records(ref))
    if payload is None:
        return
    records = await maimai_data.normalize_records(maimai_data.extract_records(payload))
    records = [item for item in records if not item["utage"]]
    records = _filter_records(records, set(tags), condition)
    records.sort(
        key=lambda item: (
            item["achievements"],
            item["dx_rating"],
            item["level_value"],
        ),
        reverse=True,
    )

    song_list = await maimai_data.get_music_data()
    total_count = 0
    for song in song_list:
        if song.get("basic_info", {}).get("genre") == "宴会場":
            continue
        for chart in song.get("charts", []):
            if _counter(song, chart, set(tags), condition):
                total_count += 1
    total_count = max(total_count, 1)
    total_pages = max(1, (total_count + PAGE_SIZE - 1) // PAGE_SIZE)
    page = _clamp_page(raw_page)
    start = (page - 1) * PAGE_SIZE
    if start >= len(records):
        await maimai_data.send_sticker(ctx, OUT_OF_RANGE, "struggle.png")
        return
    page_records = records[start : start + PAGE_SIZE]
    rank_counts, combo_counts = _counts(records)
    cards = [
        maimai_data.record_card(item, tags, start + index + 1)
        for index, item in enumerate(page_records)
    ]
    data = {
        "user": user,
        "records": cards,
        "pageNumber": page,
        "totalPages": total_pages,
        "rankCounts": rank_counts,
        "comboCounts": combo_counts,
        "totalCount": total_count,
        "startIndex": start,
        "tags": tags,
        "condition": condition or "",
        "version": "Ver.DX",
        "now": datetime.now(ZoneInfo(settings.timezone)).strftime("%Y/%m/%d %H:%M%z"),
    }
    await maimai_data.render_media(
        ctx,
        "score-list",
        data,
        "成绩表",
        _summary(user, page, total_pages, page_records),
        at_sender=False,
    )


@commands.command(COMPLIST_ENTRY)
async def _complist(ctx: Any, params: dict[str, str]) -> None:
    level = params["level"]
    page = params.get("page")
    if level.isdigit() or level.endswith("+"):
        await _run(ctx, ["level"], level, page)
    else:
        await _run(
            ctx, ["version"], json.dumps({"version": level, "diff": None}), page
        )


@commands.command(SUNNLIST_ENTRY)
async def _sunnlist(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["sun"], None, params.get("page"))


@commands.command(LOCKLIST_ENTRY)
async def _locklist(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["lock"], None, params.get("page"))


@commands.command(STARLIST_ENTRY)
async def _starlist(ctx: Any, params: dict[str, str]) -> None:
    stars = _parse_stars(params["dx_star_count"])
    await _run(ctx, ["dx_star"], json.dumps(stars), params.get("page"))


@commands.command(RANKLIST_ENTRY)
async def _ranklist(ctx: Any, params: dict[str, str]) -> None:
    text = params["rate_rules"].replace("+", "p").casefold()
    rules = re.findall(r"s{1,3}p?|a{1,3}|b{1,3}|[cd]", text, re.IGNORECASE)
    await _run(ctx, ["rank"], json.dumps(rules), params.get("page"))


@commands.command(APLIST_ENTRY)
async def _aplist(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["combo"], "AllPerfect", params.get("page"))


@commands.command(FCLIST_ENTRY)
async def _fclist(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["combo"], "FullCombo", params.get("page"))
