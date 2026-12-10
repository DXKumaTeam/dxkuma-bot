"""成绩查询（B50 及其全部 tag 变体）。"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from dxkuma_bot.adapters.db import repo
from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.http import maimai_data
from dxkuma_bot.adapters.http.lemonkuma import ConsentRequired, LemonError, lemon_client
from dxkuma_bot.application import commands, menus
from dxkuma_bot.application.registry import (
    Button,
    Entry,
    MenuPage,
    Param,
    Scene,
    registry,
)
from dxkuma_bot.config import settings

BIND_HINT = "你还没有绑定查分器呢，可以试试发送“dlx 绑定”进行绑定mai~"
DATA_ERROR = "（数据源出了点问题）"
DENIED = "他不允许别人查询他的成绩mai~"
MASK_MUTEX = frozenset({"fit_level", "old", "dx_score", "lock", "sun"})
PROCESSERS = frozenset(
    {"coop", "steal", "best", "old", "fit_level", "dx_score", "std_dev"}
)


def _privacy(is_self: bool) -> str:
    who = "你" if is_self else "他"
    return f"{who}在查分器启用了隐私，或者没有同意查分器的用户协议mai~"


def _not_found(is_self: bool) -> str:
    return "迪拉熊没有找到你的信息mai~" if is_self else "迪拉熊没有找到他的信息mai~"


@dataclass
class Target:
    user_id: int
    is_self: bool
    allowed: bool = True


async def resolve_target(ctx: Any) -> Target:
    target = Target(ctx.user_id, True)
    denied = False
    for mention in getattr(ctx.event, "mentions", None) or []:
        if getattr(mention, "is_you", False) or getattr(mention, "bot", False):
            continue
        openid = getattr(mention, "member_openid", None) or getattr(mention, "id", None)
        if not openid or openid == ctx.openid:
            continue
        async with session_scope() as db:
            user = await repo.resolve_user(db, openid)
            config = await repo.get_config(db, user.id)
            allowed = config.allow_other
        if allowed:
            return Target(user.id, False)
        denied = True
        target = Target(user.id, False, False)
    if denied:
        await maimai_data.send_sticker(ctx, DENIED, "block.png")
    return target


async def _subject(ctx: Any, user_id: int, *, is_self: bool) -> str | None:
    async with session_scope() as db:
        ref = await repo.subject_ref_for(db, user_id)
    if ref:
        return ref
    if is_self:
        await maimai_data.send_sticker(ctx, BIND_HINT, "struggle.png")
    else:
        await maimai_data.send_sticker(
            ctx,
            "他还没有绑定查分器呢，可以试试让他发送“dlx 绑定”进行绑定mai~",
            "struggle.png",
        )
    return None


async def _api(ctx: Any, awaitable: Any, *, is_self: bool) -> Any | None:
    try:
        return await awaitable
    except ConsentRequired:
        await maimai_data.send_sticker(ctx, BIND_HINT, "struggle.png")
    except LemonError as exc:
        if exc.code == "MASKED":
            await maimai_data.send_sticker(ctx, _privacy(is_self), "struggle.png")
        elif exc.code == "NOT_FOUND":
            await maimai_data.send_sticker(ctx, _not_found(is_self), "struggle.png")
        else:
            await maimai_data.send_sticker(ctx, DATA_ERROR, "awkward.png")
    except Exception:
        await maimai_data.send_sticker(ctx, DATA_ERROR, "awkward.png")
    return None


def _parse_stars(raw: str) -> list[int]:
    return [int(char) for char in raw if char.isdigit()]


def _parse_rate_rules(raw: str) -> list[str]:
    text = raw.replace("+", "p").casefold()
    return re.findall(r"s{1,3}p?|a{1,3}|b{1,3}|[cd]", text, re.IGNORECASE)


def _parse_rr_rating(raw: str) -> str | None:
    match = re.fullmatch(r"50\s*(\d+)", raw)
    return match.group(1) if match else None


BEST50_ENTRY = Entry(
    id="maimai.bests.b50",
    title="B50",
    aliases=(r"(?i:b?50)",),
    panel=True,
    panel_text="b50",
)
ANI50_ENTRY = Entry(
    id="maimai.bests.ani50", title="动画 B50", aliases=(r"(?i:ani?(?:50)?)",)
)
BEST40_ENTRY = Entry(id="maimai.bests.b40", title="旧版 B40", aliases=(r"(?i:b?40)",))
FIT50_ENTRY = Entry(
    id="maimai.bests.fit50",
    title="拟合 B50",
    aliases=(r"(?i:fit?(?:50)?)", r"(?i:f50)"),
)
DXS50_ENTRY = Entry(
    id="maimai.bests.dxs50",
    title="准度 B50",
    aliases=(r"(?i:sc(?:50)?)", r"(?i:s50)"),
)
STAR50_ENTRY = Entry(
    id="maimai.bests.star50",
    title="星星 B50",
    aliases=(r"(?i:xx?50)",),
    params=(
        Param(
            "dx_star_count",
            r"(?i:(?>\s*[0-5])+)",
            error=(
                "xx50后面要接上你想查的星星难度数字（0-5），"
                "比如「dlxxx50012」mai~"
            ),
        ),
    ),
)
RANK50_ENTRY = Entry(
    id="maimai.bests.rank50",
    title="评级 B50",
    aliases=(r"(?i:ra(?:50)?)", r"(?i:r50)"),
    params=(
        Param(
            "rate_rules",
            r"(?i:(?>(?:\s*(?:s{1,3}(?:p|\+)?|a{1,3}|b{1,3}|[cd]))+))",
            error=(
                "ra50后面要接上你想查的评级（sss/s/a/b/c/d），"
                "比如「dlxra50a」mai~"
            ),
        ),
    ),
)
AP50_ENTRY = Entry(
    id="maimai.bests.ap50", title="AP50", aliases=(r"(?i:ap(?:50)?)",)
)
FC50_ENTRY = Entry(
    id="maimai.bests.fc50", title="FC50", aliases=(r"(?i:fc(?:50)?)",)
)
TS50_ENTRY = Entry(
    id="maimai.bests.ts50", title="偷师 50", aliases=(r"(?i:cf(?:50)?)",)
)
CO50_ENTRY = Entry(
    id="maimai.bests.co50", title="合作 50", aliases=(r"(?i:co(?:50)?)",)
)
SD50_ENTRY = Entry(
    id="maimai.bests.sd50", title="标准差 B50", aliases=(r"(?i:[sf]d(?:50)?)",)
)
ALL50_ENTRY = Entry(
    id="maimai.bests.all50",
    title="全最佳",
    aliases=(r"(?i:all?(?:50)?)", r"(?i:b)"),
)
RR50_ENTRY = Entry(
    id="maimai.bests.rr50",
    title="人权曲",
    aliases=(r"(?i:rr)", r"(?i:ll)", r"(?i:max?)"),
    params=(
        Param(
            "rating",
            r"(?i:(?:50)?(?:\s*\d+)?)",
            required=False,
            error="rr50后面的评分格式好像不太对哦~",
        ),
    ),
)
SUNN50_ENTRY = Entry(
    id="maimai.bests.sunn50",
    title="寸止 50",
    aliases=(r"(?i:(?:sunn?|cun|[寸🤏])(?:50)?)",),
)
LOCK50_ENTRY = Entry(
    id="maimai.bests.lock50",
    title="锁血 50",
    aliases=(r"(?i:(?:suo|[锁🔒])(?:50)?)",),
)


def _sort_bests(records: list[dict]) -> list[dict]:
    return sorted(
        records,
        key=lambda item: (
            item["dx_rating"],
            item["level_value"],
            item["achievements"],
        ),
        reverse=True,
    )


def _split(
    records: list[dict], ever_quota: int = 35, current_quota: int = 15
) -> tuple[list[dict], list[dict]]:
    ever = [item for item in records if not item["in_current_version"]][:ever_quota]
    current = [item for item in records if item["in_current_version"]][:current_quota]
    return ever, current


def _best_split(records: list[dict]) -> tuple[list[dict], list[dict]]:
    ever: list[dict] = []
    current: list[dict] = []
    for record in _sort_bests(records):
        if len(ever) >= 35 and len(current) >= 15:
            break
        if record["in_current_version"]:
            bucket = current if len(current) < 15 else ever
        else:
            bucket = ever if len(ever) < 35 else current
        bucket.append(record)
    return ever, current


def _combo_ok(record: dict, condition: str) -> bool:
    combo = record["combo"]
    if condition.casefold() == "allperfect":
        return combo in (3, 4)
    if condition.casefold() == "fullcombo":
        return combo >= 1
    return True


def _lock_span(record: dict) -> tuple[float, float]:
    notes = record["notes"]
    total = (notes[0] + notes[3] + notes[1] * 2 + notes[2] * 3 + notes[4] * 5) * 5
    score_bound = (1 - (total - 1) / total) * 100 if total else 0
    break_bound = 1 / notes[4] / 2 if notes[4] > 0 else 101
    return score_bound, break_bound


def _filtered(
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


def _project_fit(records: list[dict], stats: dict) -> None:
    for record in records:
        state = maimai_data.chart_state(
            stats, str(record["song_id"]), record["difficulty"]
        )
        fit = maimai_data.fractional(state.get("fit_diff", record["level_value"]))
        original = record["level_value"]
        _, coefficient, _ = maimai_data.resolve_rank_coefficient(
            record["achievements"]
        )
        achievements = min(record["achievements"], 100.5)
        record["dx_rating"] = maimai_data.truncate_int(
            fit * achievements * coefficient
        )
        record["extra"] = original
        record["level_value"] = math.trunc(fit * 100) / 100


def _project_dx_score(records: list[dict]) -> None:
    for record in records:
        total = record["total_dx_score"]
        value = record["dx_score"] / total * 101 if total else 0.0
        rank, coefficient, _ = maimai_data.resolve_rank_coefficient(value)
        record["achievements"] = value
        record["rank"] = rank
        record["dx_rating"] = maimai_data.truncate_int(
            record["level_value"] * value * coefficient
        )


def _project_old(records: list[dict]) -> None:
    for record in records:
        _, _, coefficient = maimai_data.resolve_rank_coefficient(
            record["achievements"]
        )
        achievements = min(record["achievements"], 100.5)
        record["dx_rating"] = maimai_data.truncate_int(
            record["level_value"] * achievements * coefficient
        )


def _project_std_dev(records: list[dict], stats: dict) -> None:
    scored: list[tuple[float, dict]] = []
    for record in records:
        state = maimai_data.chart_state(
            stats, str(record["song_id"]), record["difficulty"]
        )
        deviation = maimai_data.fractional(state.get("std_dev"))
        fit = maimai_data.fractional(state.get("fit_diff", record["level_value"]))
        record["extra"] = deviation
        score = (
            record["dx_rating"]
            * (1 + deviation / 10)
            * (1 + fit / (10 if fit > 0 else 1))
        )
        scored.append((score, record))
    scored.sort(
        key=lambda item: (
            item[0],
            item[1]["level_value"],
            item[1]["achievements"],
        ),
        reverse=True,
    )
    records[:] = [record for _, record in scored]


def _process(
    records: list[dict], tags: list[str], condition: str | None, stats: dict
) -> tuple[list[dict], list[dict]]:
    tag_set = set(tags)
    filtered = _filtered(records, tag_set, condition)
    for tag in tags:
        if tag not in PROCESSERS:
            continue
        if tag == "fit_level":
            _project_fit(filtered, stats)
            return _split(_sort_bests(filtered))
        if tag == "dx_score":
            _project_dx_score(filtered)
            return _split(_sort_bests(filtered))
        if tag == "old":
            _project_old(filtered)
            return _split(_sort_bests(filtered), 25, 15)
        if tag == "std_dev":
            _project_std_dev(filtered, stats)
            return _split(filtered)
        if tag == "best":
            return _best_split(filtered)
    return _split(_sort_bests(filtered))


def _coop(records: list[dict], other: list[dict]) -> tuple[list[dict], list[dict]]:
    groups: dict[tuple[int, int], list[dict]] = {}
    for record in records:
        record["extra"] = 0
        groups.setdefault((record["song_id"], record["difficulty"]), []).append(record)
    for record in other:
        record["extra"] = 1
        groups.setdefault((record["song_id"], record["difficulty"]), []).append(record)
    winners = [_sort_bests(group)[0] for group in groups.values()]
    return _split(_sort_bests(winners))


def _steal(records: list[dict], other: list[dict]) -> tuple[list[dict], list[dict]]:
    base_ever, base_current = _split(_sort_bests(records))
    ever_min = base_ever[-1]["dx_rating"] if base_ever else 0
    current_min = base_current[-1]["dx_rating"] if base_current else 0
    handle_type = len(records) > len(other)
    process = other if handle_type else records
    control = records if handle_type else other
    lookup = {(item["song_id"], item["difficulty"]): item for item in control}
    selected = []
    for item in process:
        counterpart = lookup.get((item["song_id"], item["difficulty"]))
        if counterpart is None:
            continue
        chosen = dict(item if handle_type else counterpart)
        chosen["extra"] = (counterpart if handle_type else item)["dx_rating"]
        selected.append(chosen)

    def order(item: dict, minimum: int) -> tuple[int, int, float, float]:
        return (
            int(item["dx_rating"] > minimum),
            item["dx_rating"] - item["extra"],
            item["level_value"],
            item["achievements"],
        )

    current = sorted(
        (item for item in selected if item["in_current_version"]),
        key=lambda item: order(item, current_min),
        reverse=True,
    )[:15]
    ever = sorted(
        (item for item in selected if not item["in_current_version"]),
        key=lambda item: order(item, ever_min),
        reverse=True,
    )[:35]
    return ever, current


def _summary(
    user: dict, tags: list[str], ever: list[dict], current: list[dict]
) -> list[str]:
    title = "B50" if "common" in tags else "成绩"
    lines = [f"{user['name']} 的{title}"]
    lines.append(f"总 rating：{sum(item['dx_rating'] for item in ever + current)}")
    top = sorted(ever + current, key=lambda item: item["dx_rating"], reverse=True)[:5]
    if top:
        lines.append("最佳成绩：")
        for index, item in enumerate(top, start=1):
            diff = maimai_data.INDEX_DIFFICULTY[item["difficulty"]]
            lines.append(
                f"{index}. {item['title']} [{diff}] "
                f"{item['achievements']:.4f} (+{item['dx_rating']})"
            )
    return lines


async def _render(
    ctx: Any,
    user: dict,
    player2: dict | None,
    tags: list[str],
    condition: str,
    ever: list[dict],
    current: list[dict],
    rating_tj: bool,
) -> None:
    ever_rating = sum(item["dx_rating"] for item in ever)
    current_rating = sum(item["dx_rating"] for item in current)
    data: dict[str, Any] = {
        "user": user,
        "everRating": ever_rating,
        "currentRating": current_rating,
        "everRecords": [
            maimai_data.record_card(item, tags, index + 1)
            for index, item in enumerate(ever)
        ],
        "currentRecords": [
            maimai_data.record_card(item, tags, len(ever) + index + 1)
            for index, item in enumerate(current)
        ],
        "tags": tags,
        "condition": condition,
        "version": "Ver.DX",
        "now": datetime.now(ZoneInfo(settings.timezone)).strftime("%Y/%m/%d %H:%M%z"),
    }
    if player2 is not None:
        data["player2"] = player2
    if "common" in tags and rating_tj and (ever or current):
        data["levelSeg"] = {
            "everMax": ever[0]["dx_rating"] if ever else 0,
            "everMin": ever[-1]["dx_rating"] if ever else 0,
            "currentMax": current[0]["dx_rating"] if current else 0,
            "currentMin": current[-1]["dx_rating"] if current else 0,
        }
    await maimai_data.render_media(
        ctx, "bests", data, "成绩", _summary(user, tags, ever, current), at_sender=False
    )


async def _run(ctx: Any, tags: list[str], condition: str | None = None) -> None:
    target = await resolve_target(ctx)
    if not target.allowed:
        return
    self_ref = await _subject(ctx, ctx.user_id, is_self=True)
    if self_ref is None:
        return
    target_ref = self_ref
    if not target.is_self:
        target_ref = await _subject(ctx, target.user_id, is_self=False)
        if target_ref is None:
            return

    target_profile = await _api(
        ctx, lemon_client.profile(target_ref), is_self=target.is_self
    )
    if target_profile is None:
        return
    if target.is_self:
        self_profile = target_profile
    else:
        self_profile = await _api(ctx, lemon_client.profile(self_ref), is_self=True)
        if self_profile is None:
            return
    user = maimai_data.page_user(target_profile)
    player1 = maimai_data.page_user(self_profile)
    masked = user["mayMasked"] or player1["mayMasked"]

    tags_set = set(tags)
    if masked and MASK_MUTEX & tags_set:
        await maimai_data.send_sticker(ctx, _privacy(target.is_self), "struggle.png")
        return

    stats: dict = {}
    other_records: list[dict] = []
    other_user: dict | None = None
    if "coop" in tags_set or "steal" in tags_set:
        if target.is_self:
            return
        payload = await _api(ctx, lemon_client.bests(self_ref), is_self=True)
        if payload is None:
            return
        other = await _api(ctx, lemon_client.bests(target_ref), is_self=False)
        if other is None:
            return
        ever, current = maimai_data.extract_bests(payload)
        records = await maimai_data.normalize_records([*ever, *current])
        records = [item for item in records if not item["utage"]]
        other_ever, other_current = maimai_data.extract_bests(other)
        other_records = await maimai_data.normalize_records(
            [*other_ever, *other_current]
        )
        other_records = [item for item in other_records if not item["utage"]]
        other_user = user
        user = player1
    else:
        payload = await _api(
            ctx, lemon_client.bests(target_ref), is_self=target.is_self
        )
        if payload is None:
            return
        ever, current = maimai_data.extract_bests(payload)
        records = await maimai_data.normalize_records([*ever, *current])
        records = [item for item in records if not item["utage"]]
        if tags_set & {"fit_level", "std_dev"}:
            stats = await maimai_data.get_chart_stats()

    if "coop" in tags_set:
        ever, current = _coop(records, other_records)
    elif "steal" in tags_set:
        ever, current = _steal(records, other_records)
    else:
        ever, current = _process(records, tags, condition, stats)

    async with session_scope() as db:
        config = await repo.get_config(db, target.user_id)
        rating_tj = config.rating_tj
    render_user = player1 if (tags_set & {"coop", "steal"}) else user
    await _render(
        ctx,
        render_user,
        other_user,
        tags,
        condition or "",
        ever,
        current,
        rating_tj,
    )


@commands.command(BEST50_ENTRY)
async def _b50(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["common"])


@commands.command(ANI50_ENTRY)
async def _ani50(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["common", "anime"])


@commands.command(BEST40_ENTRY)
async def _b40(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["old"])


@commands.command(FIT50_ENTRY)
async def _fit50(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["fit_level"])


@commands.command(DXS50_ENTRY)
async def _dxs50(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["dx_score"])


@commands.command(STAR50_ENTRY)
async def _star50(ctx: Any, params: dict[str, str]) -> None:
    stars = _parse_stars(params["dx_star_count"])
    await _run(ctx, ["filter", "dx_star"], json.dumps(stars))


@commands.command(RANK50_ENTRY)
async def _rank50(ctx: Any, params: dict[str, str]) -> None:
    rules = _parse_rate_rules(params["rate_rules"])
    await _run(ctx, ["filter", "rank"], json.dumps(rules))


@commands.command(AP50_ENTRY)
async def _ap50(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["filter", "combo"], "AllPerfect")


@commands.command(FC50_ENTRY)
async def _fc50(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["filter", "combo"], "FullCombo")


@commands.command(TS50_ENTRY)
async def _ts50(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["steal"])


@commands.command(CO50_ENTRY)
async def _co50(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["coop"])


@commands.command(SD50_ENTRY)
async def _sd50(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["std_dev"])


@commands.command(ALL50_ENTRY)
async def _all50(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["best"])


@commands.command(SUNN50_ENTRY)
async def _sunn50(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["filter", "sun"])


@commands.command(LOCK50_ENTRY)
async def _lock50(ctx: Any, params: dict[str, str]) -> None:
    await _run(ctx, ["filter", "lock"])


def _riren_user(rating: int) -> dict:
    return maimai_data.page_user(
        {
            "name": "ＤＸＫｕｍａ",
            "dxRating": rating,
            "titleColor": "Rainbow",
            "title": "でらっくま",
            "gradeRank": "HiddenKaiden",
            "classRank": "Legend",
            "iconId": 101,
            "plateId": 55103,
            "frameId": 109101,
            "prober": "DivingFish",
        }
    )


async def _riren_records() -> tuple[list[dict], list[dict]]:
    song_list = await maimai_data.get_music_data()
    current_title = maimai_data.current_version_title(song_list)
    records: list[dict] = []
    for song in song_list:
        if song.get("basic_info", {}).get("genre") == "宴会場":
            continue
        for index, chart in enumerate(song.get("charts", [])):
            notes = chart.get("notes")
            ds = song.get("ds", [])
            if not notes or index >= len(ds):
                continue
            total = sum(notes)
            records.append(
                {
                    "difficulty": index,
                    "song_id": int(song["id"]),
                    "song_type": 2 if song.get("type") == "DX" else 0,
                    "title": song.get("title", ""),
                    "level": chart.get("level", ""),
                    "level_value": maimai_data.fractional(ds[index]),
                    "notes": notes,
                    "total_dx_score": total * 3,
                    "dx_score": total * 3,
                    "dx_score_rank": 5,
                    "rank": 13,
                    "achievements": 101.0,
                    "combo": 4,
                    "sync": 5,
                    "dx_rating": maimai_data.truncate_int(
                        maimai_data.fractional(ds[index]) * 2814 / 125
                    ),
                    "extra": 0.0,
                    "version_title": song.get("basic_info", {}).get("from", ""),
                    "in_current_version": (
                        song.get("basic_info", {}).get("from", "") == current_title
                    ),
                    "jacket_url": maimai_data.jacket_url(int(song["id"])),
                    "utage": False,
                }
            )
    return _split(_sort_bests(records))


@commands.command(RR50_ENTRY)
async def _rr50(ctx: Any, params: dict[str, str]) -> None:
    raw = params.get("rating")
    rating = _parse_rr_rating(raw) if raw is not None else None
    if rating is not None and int(rating) < 0:
        await maimai_data.send_sticker(ctx, "DX分数太低了mai~", "struggle.png")
        return
    ever, current = await _riren_records()
    total = sum(item["dx_rating"] for item in ever + current)
    await _render(
        ctx, _riren_user(total), None, ["riren"], rating or "", ever, current, False
    )


registry.page(
    MenuPage(
        id="page.maimai",
        title="成绩工具",
        parent="root.group",
        buttons=(
            Button(action="open", label="B50 成绩", args={"page": "page.maimai.tags"}),
            Button(action="open", label="成绩表", args={"page": "page.maimai.list"}),
            Button(action="open", label="乐曲工具", args={"page": "page.maimai.music"}),
            Button(action="enter", label="科技含量", enter_text="科技含量"),
            menus.nav_button("返回", "root.group"),
        ),
    )
)
registry.page(
    MenuPage(
        id="page.maimai.c2c",
        title="成绩工具",
        parent="root.c2c",
        scenes=frozenset({Scene.C2C}),
        buttons=(
            Button(action="open", label="B50 成绩", args={"page": "page.maimai.tags"}),
            Button(action="open", label="成绩表", args={"page": "page.maimai.list"}),
            Button(action="open", label="乐曲工具", args={"page": "page.maimai.music"}),
            Button(action="enter", label="科技含量", enter_text="科技含量"),
            menus.nav_button("返回", "root.c2c"),
        ),
    )
)
registry.page(
    MenuPage(
        id="page.maimai.tags",
        title="B50 成绩",
        buttons=(
            Button(action="enter", label="B50", enter_text="b50 "),
            Button(action="enter", label="动画 B50", enter_text="ani50 "),
            Button(action="enter", label="旧版 B40", enter_text="b40 "),
            Button(action="enter", label="拟合 B50", enter_text="fit50 "),
            Button(action="enter", label="准度 B50", enter_text="s50 "),
            Button(action="enter", label="星星 B50", enter_text="xx50 "),
            Button(action="enter", label="评级 B50", enter_text="ra50 "),
            Button(action="enter", label="AP50", enter_text="ap50 "),
            Button(action="enter", label="FC50", enter_text="fc50 "),
            Button(action="enter", label="偷师 50", enter_text="cf50 "),
            Button(action="enter", label="合作 50", enter_text="co50 "),
            Button(action="enter", label="标准差 B50", enter_text="fd50 "),
            Button(action="enter", label="全最佳", enter_text="all50 "),
            Button(action="enter", label="人权曲", enter_text="rr50 "),
            Button(action="enter", label="寸止 B50", enter_text="sun50 "),
            Button(action="enter", label="锁血 B50", enter_text="suo50 "),
            menus.nav_button("返回", "page.maimai"),
        ),
    )
)
registry.page(
    MenuPage(
        id="page.maimai.list",
        title="成绩表",
        buttons=(
            Button(action="enter", label="按等级/版本", enter_text="list "),
            Button(action="enter", label="星星表", enter_text="xx表 "),
            Button(action="enter", label="评级表", enter_text="ra表 "),
            Button(action="enter", label="AP 表", enter_text="ap表 "),
            Button(action="enter", label="FC 表", enter_text="fc表 "),
            Button(action="enter", label="寸止表", enter_text="sunlist "),
            Button(action="enter", label="锁血表", enter_text="suolist "),
            menus.nav_button("返回", "page.maimai"),
        ),
    )
)
registry.page(
    MenuPage(
        id="page.maimai.music",
        title="乐曲工具",
        buttons=(
            Button(action="enter", label="谱面信息", enter_text="chart "),
            Button(action="enter", label="随机谱面", enter_text="rand "),
            Button(action="enter", label="今日舞萌", enter_text="mai什么"),
            Button(action="enter", label="单曲成绩", enter_text="rec "),
            Button(action="enter", label="理论值表", enter_text="achv "),
            Button(action="enter", label="点歌", enter_text="req "),
            Button(action="enter", label="查看别名", enter_text="alias "),
            menus.nav_button("返回", "page.maimai"),
        ),
    )
)
