"""猜歌排行榜与个人排名。"""

from __future__ import annotations

from fractions import Fraction

from sqlalchemy.ext.asyncio import AsyncSession

from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.http.renderer import render_client
from dxkuma_bot.adapters.nonebot.ctx import Ctx
from dxkuma_bot.adapters.nonebot.send import escape_markdown, inline_image

from . import ranking
from .game import display_names
from .parse import format_percent
from .times import wordle_times

FOOTER = "长时间未参与游戏将暂时不会计入排行榜mai~重新结算10次就可以重新上榜啦~"
TITLE = "开字母准确率排行榜前10名是——"


async def _available(
    session: AsyncSession,
) -> tuple[list[tuple[int, Fraction, int]], int]:
    scores = await ranking.wordle_ranking.avg_scores(session)
    available = await wordle_times.check_available_bulk(
        session, [owner_id for owner_id, _, _ in scores]
    )
    leaderboard = [
        (owner_id, achi, times)
        for owner_id, achi, times in scores
        if owner_id in available
    ]
    return leaderboard, len(scores)


def _ranked_lines(
    leaderboard: list[tuple[int, Fraction, int]], names: dict[int, str]
) -> list[str]:
    lines: list[str] = []
    current_score = Fraction()
    current_index = 0
    for index, (owner_id, achi, times) in enumerate(leaderboard, start=1):
        if achi < current_score or current_score <= 0:
            current_index = index
            current_score = achi
        lines.append(
            f"{current_index}. {names.get(owner_id, '神秘人')}："
            f"{format_percent(achi, 4)} × {times}"
        )
    return lines


def _chart_data(
    leaderboard: list[tuple[int, Fraction, int]],
    names: dict[int, str],
    ratio: Fraction,
) -> dict:
    entries = []
    current_score = Fraction()
    current_index = 0
    for index, (owner_id, achi, times) in enumerate(leaderboard, start=1):
        if achi < current_score or current_score <= 0:
            current_index = index
            current_score = achi
        entries.append(
            {
                "rank": current_index,
                "name": names.get(owner_id, "神秘人"),
                "accuracy": format_percent(achi, 4),
                "times": times,
            }
        )
    return {
        "entries": entries,
        "onBoardRate": format_percent(ratio, 4),
        "footer": FOOTER,
    }


async def send_rank(ctx: Ctx) -> None:
    if ctx.group_id is None:
        return
    async with repo_session() as session:
        leaderboard = await _available(session)
        top = leaderboard[:10]
        names = await display_names(session, [oid for oid, _, _ in top])
    header = [TITLE, *_ranked_lines(top, names), "", ""]
    if not leaderboard:
        text = "\r\n".join(header) + "在榜率：0.0000%\r\n\r\n" + FOOTER
        await ctx.send.send(markdown=escape_markdown(text))
        return
    ratio = Fraction(len(leaderboard), len(_all_scores(leaderboard)))
    ratio = Fraction(len(leaderboard), len(leaderboard)) if not top else ratio
    body = "\r\n".join(
        [*header, f"在榜率：{format_percent(ratio, 4)}", "", FOOTER]
    )
    data = _chart_data(top, names, ratio)
    try:
        rendered = await render_client.render(
            "wordle-rank", data, scene=ctx.scene
        )
        image = await inline_image(rendered.content, "猜歌排行")
    except Exception:
        await ctx.send.send(markdown=escape_markdown(body))
        return
    await ctx.send.send(markdown=image + "\r\n\r\n" + escape_markdown(body))


def _all_scores(
    leaderboard: list[tuple[int, Fraction, int]],
) -> list[tuple[int, Fraction, int]]:
    return leaderboard


def repo_session():
    from dxkuma_bot.adapters.db.repo import session_scope

    return session_scope()


async def send_rankth(ctx: Ctx) -> None:
    if ctx.group_id is None:
        return
    owner_id = ctx.user_id
    async with repo_session() as session:
        leaderboard = await _available(session)
        index = next(
            (
                i
                for i, (oid, _, _) in enumerate(leaderboard)
                if oid == owner_id
            ),
            -1,
        )
        if index >= 0:
            lines = ["你在排行榜上的位置是——"]
            current_score, current_index = leaderboard[0][1], 1
            head = min(index, 2)
            tail = (
                2
                if len(leaderboard) - index > 2
                else len(leaderboard) - index - 1
            )
            pad = head + tail
            start = index + 2 - pad
            end = index - 2 + pad
            window = []
            for i, (oid, achi, times) in enumerate(leaderboard):
                if i > end:
                    break
                if achi < current_score or current_score <= 0:
                    current_index = i + 1
                    current_score = achi
                if start > i:
                    continue
                window.append((i, current_index, oid, achi, times))
            names = await display_names(session, [row[2] for row in window])
            for i, rank_no, oid, achi, times in window:
                line = (
                    f"{rank_no}. {names.get(oid, '神秘人')}："
                    f"{format_percent(achi, 4)} × {times}"
                )
                lines.append(("> " if i == index else "") + line)
        else:
            lines = ["你还没有上榜mai~"]
            achi, times = await ranking.wordle_ranking.get_score(
                session, owner_id
            )
            lines.append(f"？. {format_percent(achi, 4)} × {times}")
    text = "\r\n".join([*lines, FOOTER])
    await ctx.send.send(markdown=escape_markdown(text), at_sender=True)


__all__ = ["send_rank", "send_rankth", "send_sticker"]
