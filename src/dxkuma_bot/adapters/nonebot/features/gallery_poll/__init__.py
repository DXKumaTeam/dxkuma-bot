from __future__ import annotations

from dxkuma_bot.adapters.db.repo import user_hash
from dxkuma_bot.adapters.nonebot.features.gallery_picture import helpers
from dxkuma_bot.application import actions


@actions.action("page.gallery", "like")
async def _like(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    value = str(payload.args.get("item_id") or "")
    if not value:
        return
    await helpers.record_like(value, user_hash(ctx.user_id))
    await ctx.send.text("谢谢你的点赞mai~")
