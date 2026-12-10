from __future__ import annotations

from sqlalchemy import func, select

from dxkuma_bot.adapters.db.models import BvidRecord, Identity, RankingRecord
from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.nonebot.features.gallery_picture import helpers
from dxkuma_bot.adapters.nonebot.send import escape_markdown
from dxkuma_bot.application import commands
from dxkuma_bot.application.registry import Entry, Scene

UNKNOWN_NICKNAME = "神秘人"
TOP_COUNT = 5

RANK = Entry(
    id="rank",
    title="厨力榜",
    aliases=(r"(?:厨力(?:排行)?榜|rank)",),
    scenes=frozenset({Scene.GROUP}),
)


async def _names(owner_ids: list[int]) -> dict[int, str]:
    if not owner_ids:
        return {}
    stmt = select(Identity.user_id, Identity.external_id).where(
        Identity.platform == "qqapi", Identity.user_id.in_(owner_ids)
    )
    async with session_scope() as db:
        rows = (await db.execute(stmt)).all()
    return {row[0]: row[1][-6:] if row[1] else UNKNOWN_NICKNAME for row in rows}


async def _library_counts() -> tuple[int, int, int]:
    sfw = len(helpers.list_pictures(helpers.SFW_DIR))
    nsfw = len(helpers.list_pictures(helpers.NSFW_DIR))
    async with session_scope() as db:
        videos = await db.scalar(select(func.count()).select_from(BvidRecord)) or 0
    return sfw, nsfw, videos


@commands.command(RANK)
async def _rank(ctx, params) -> None:  # type: ignore[no-untyped-def]
    if ctx.group_id is None:
        return
    key = helpers.week_key()
    async with session_scope() as db:
        total = (
            RankingRecord.sfw_count
            + RankingRecord.nsfw_count
            + RankingRecord.video_count
        ).label("total")
        stmt = select(RankingRecord.owner_id, total).where(
            RankingRecord.week_key == key
        )
        rows = (await db.execute(stmt)).all()
    rows.sort(key=lambda row: row[1], reverse=True)
    top = rows[:TOP_COUNT]
    names = await _names([row[0] for row in top])

    lines = ["本周迪拉熊厨力最高的人是——"]
    for index, (owner_id, count) in enumerate(top, start=1):
        name = names.get(owner_id, UNKNOWN_NICKNAME)
        lines.append(f"{index}. {name}：{count}")
    lines.append("迪拉熊给上面每位宝宝大大的拥抱~")
    lines.append("（迪拉熊只记得住一周内的积分）")
    lines.append("")
    sfw, nsfw, videos = await _library_counts()
    lines.append(f"图库：{sfw}:{nsfw}")
    lines.append(f"视频库：{videos}")

    await ctx.send.send(markdown=escape_markdown("\r\n".join(lines)))
