"""科技含量（成绩合法性检测）。"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from dxkuma_bot.adapters.db import repo
from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.http import maimai_data
from dxkuma_bot.adapters.http.lemonkuma import ConsentRequired, LemonError, lemon_client
from dxkuma_bot.application import commands
from dxkuma_bot.application.registry import Entry

from .verification import Combo, Legality, check

BIND_HINT = "你还没有绑定查分器呢，可以试试发送“dlx 绑定”进行绑定mai~"
DATA_ERROR = "（数据源出了点问题）"
PROGRESS = "迪拉熊正在仔细检查你的成绩哦，稍等一下mai~"
DISCLAIMER = "⚠️ 检测结果仅供参考，算法无法保证绝对精确"
CONCURRENCY = 4

CHECK_ENTRY = Entry(
    id="maimai.check.tech",
    title="科技含量",
    aliases=(r"(?i:科技含量|tech)",),
    bypass_prefix=True,
    panel=True,
    panel_text="科技含量",
)

_COMBO = {
    1: Combo.FC,
    2: Combo.FCP,
    3: Combo.AP,
    4: Combo.APP,
}


def _report_text(
    total: int,
    flagged: list[dict],
    elapsed: float,
) -> str:
    minutes, seconds = divmod(int(elapsed), 60)
    average = elapsed / total * 1000 if total else 0
    if not flagged:
        return (
            f"迪拉熊没有在你的成绩中发现明显不正常的成绩mai~\r\n\r\n"
            f"检测耗时：{minutes}:{seconds:02d}（{average:.1f}毫秒/条）\r\n"
            f"{DISCLAIMER}"
        )
    percent = (total - len(flagged)) / total * 100 if total else 0.0
    lines = [f"正常成绩占比：{percent:.1f}%", ""]
    for record in flagged[:10]:
        lines.append(
            f"{record['id']}：{record['title']} [{record['diff']}] - "
            f"{record['achievements']:.4f}"
        )
    lines.append(
        f"……共{len(flagged)}条\r\n\r\n"
        f"检测耗时：{minutes}:{seconds:02d}（{average:.1f}毫秒/条）\r\n"
        f"{DISCLAIMER}"
    )
    return "\r\n".join(lines)


def _report_data(
    total: int, flagged: list[dict], elapsed: float
) -> dict[str, Any]:
    minutes, seconds = divmod(int(elapsed), 60)
    average = elapsed / total * 1000 if total else 0
    return {
        "total": total,
        "flagged": flagged[:10],
        "flaggedCount": len(flagged),
        "normalPercent": (total - len(flagged)) / total * 100 if total else 0.0,
        "elapsed": f"{minutes}:{seconds:02d}",
        "averageMs": round(average, 1),
        "disclaimer": DISCLAIMER,
    }


def _resolve_song(
    record: dict, song_index: dict[str, dict]
) -> tuple[dict | None, str | None]:
    """Map a record's song id to the static library.

    Lemonkuma may expose either base ids (DX needs +10000) or already shifted
    ids, and utage ids may carry an extra +10000 as well, so accept both forms
    and pick the one whose chart type matches the record.
    """
    song_type = record["song_type"]
    song_id = record["song_id"]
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


async def _load_notes(
    record: dict, song: dict, lookup_id: str
) -> dict | None:
    index = record["difficulty"]
    charts = song.get("charts", [])
    if record["song_type"] == 3 and len(charts) == 2:
        notes = [*_notes(charts[0]), *_notes(charts[1])]
        combined = [a + b for a, b in zip(notes[:5], notes[5:], strict=False)]
        return {"song": song, "id": lookup_id, "notes": combined, "utage2": True}
    if index >= len(charts):
        return None
    return {
        "song": song,
        "id": lookup_id,
        "notes": _notes(charts[index]),
        "utage2": False,
    }


def _notes(chart: dict) -> list[int]:
    notes = list(chart.get("notes") or [])
    if len(notes) < 5:
        notes.insert(3, 0)
    return [int(value) for value in notes]


async def _check_record(
    record: dict,
    song_index: dict[str, dict],
    semaphore: asyncio.Semaphore,
) -> dict | None:
    song, lookup_id = _resolve_song(record, song_index)
    if song is None or lookup_id is None:
        return None
    achievement = record["achievements"]
    utage_pair = record["song_type"] == 3 and len(song.get("charts", [])) == 2

    if utage_pair:
        first = _notes(song["charts"][0])
        second = _notes(song["charts"][1])
        combined = [a + b for a, b in zip(first, second, strict=False)]
        async with semaphore:
            result = await check(achievement / 2.0, combined)
    else:
        loaded = await _load_notes(record, song, lookup_id)
        if loaded is None:
            return None
        async with semaphore:
            result = await check(
                achievement,
                loaded["notes"],
                combo=_COMBO.get(record["combo"]),
                dx_score=record["dx_score"],
            )

    if result is Legality.LEGAL:
        return None
    return {
        "title": song.get("title") or record["title"],
        "id": lookup_id,
        "diff": maimai_data.INDEX_DIFFICULTY[record["difficulty"]],
        "ra": record["dx_rating"],
        "achievements": achievement,
    }


@commands.command(CHECK_ENTRY)
async def _tech(ctx: Any, params: dict[str, str]) -> None:
    async with session_scope() as db:
        ref = await repo.subject_ref_for(db, ctx.user_id)
    if ref is None:
        await maimai_data.send_sticker(ctx, BIND_HINT, "struggle.png")
        return
    try:
        payload = await lemon_client.all_records(ref)
    except ConsentRequired:
        await maimai_data.send_sticker(ctx, BIND_HINT, "struggle.png")
        return
    except LemonError as exc:
        if exc.code == "NOT_FOUND":
            await maimai_data.send_sticker(
                ctx, "迪拉熊没有找到你的信息mai~", "struggle.png"
            )
        else:
            await maimai_data.send_sticker(ctx, DATA_ERROR, "awkward.png")
        return
    except Exception:
        await maimai_data.send_sticker(ctx, DATA_ERROR, "awkward.png")
        return

    raw = maimai_data.extract_records(payload)
    records = await maimai_data.normalize_records(raw)
    if not records:
        await maimai_data.send_sticker(ctx, DATA_ERROR, "awkward.png")
        return

    await ctx.send.send(markdown=PROGRESS)
    song_list = await maimai_data.get_music_data()
    song_index = {song["id"]: song for song in song_list}
    total = len(records)
    semaphore = asyncio.Semaphore(CONCURRENCY)

    start = time.perf_counter()
    checked = await asyncio.gather(
        *(_check_record(record, song_index, semaphore) for record in records)
    )
    elapsed = time.perf_counter() - start
    flagged = sorted(
        (item for item in checked if item is not None),
        key=lambda item: item.get("ra") or 0,
        reverse=True,
    )
    await maimai_data.render_inline(
        ctx,
        "check-report",
        _report_data(total, flagged, elapsed),
        "科技检测报告",
        [_report_text(total, flagged, elapsed)],
    )
