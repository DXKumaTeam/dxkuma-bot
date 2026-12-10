from __future__ import annotations

from bilibili_api import ResponseCodeException, video
from nonebot.adapters.qq.models import MessageCardContent
from sqlalchemy import func, select

from dxkuma_bot.adapters.db.models import BvidRecord
from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.nonebot.features.gallery_picture import helpers
from dxkuma_bot.adapters.nonebot.send import (
    escape_markdown,
    image_line,
    link_button,
)
from dxkuma_bot.application import commands, menus
from dxkuma_bot.application.registry import (
    Button,
    ButtonKind,
    Entry,
    MenuPage,
    Scene,
    registry,
)

RAND_VIDEO = Entry(
    id="gallery.video",
    title="随机迪拉熊视频",
    aliases=(
        r"(?:随机)?(?:迪拉熊|dlx)(?:视频|sp|v)",
        r"(?:视频|sp|v)",
    ),
    bypass_prefix=True,
    panel=True,
    panel_text="随机迪拉熊视频",
)

groups: dict[str, list] = {}

registry_page = MenuPage(
    id="page.gallery",
    title="迪拉熊图库",
    parent="root.group",
    scenes=frozenset({Scene.GROUP}),
    buttons=(
        Button(
            kind=ButtonKind.ENTER,
            action="enter",
            label="来张图",
            enter_text="随机迪拉熊",
        ),
        Button(
            kind=ButtonKind.ENTER,
            action="enter",
            label="来段视频",
            enter_text="随机迪拉熊视频",
        ),
        menus.nav_button("返回", "root.group"),
    ),
)


def _load_pages() -> None:
    if not registry.page_by_id("page.gallery"):
        registry.page(registry_page)


_load_pages()


async def _random_bvids(limit: int = 3) -> list[str]:
    async with session_scope() as db:
        stmt = select(BvidRecord.bvid).order_by(func.random()).limit(limit)
        return list(await db.scalars(stmt))


async def _video_info(bvids: list[str]) -> tuple[str, dict] | None:
    for bvid in bvids:
        try:
            info = await video.Video(bvid=bvid).get_info()
        except ResponseCodeException:
            continue
        return bvid, info
    return None


def _card(title: str, desc: str, pic_url: str, url: str) -> MessageCardContent:
    return MessageCardContent(
        title=(title[:50] or "视频"),
        description=(desc[:200] or "视频描述"),
        url=url,
        pic_url=pic_url,
    )


async def _send_link(
    ctx, title: str, desc: str, pic_url: str, video_url: str
) -> None:  # type: ignore[no-untyped-def]
    lines = [escape_markdown(title)]
    if desc:
        lines.append(escape_markdown(desc))
    if pic_url:
        lines.append(image_line("预览", pic_url, 320, 180))
    await ctx.send.send(
        markdown="\r\n".join(lines),
        keyboard_rows=[[link_button("去看视频", video_url)]],
    )


async def _send_card_or_link(
    ctx, title: str, desc: str, pic_url: str, video_url: str
) -> None:  # type: ignore[no-untyped-def]
    if pic_url.startswith("https://"):
        try:
            sent = await ctx.send.send(card=_card(title, desc, pic_url, video_url))
        except Exception:  # noqa: BLE001
            sent = None
        if sent is not None:
            return
    await _send_link(ctx, title, desc, pic_url, video_url)


@commands.command(RAND_VIDEO)
async def _random_video(ctx, params) -> None:  # type: ignore[no-untyped-def]
    text = ctx.event.get_plaintext().strip()
    if not helpers.video_text_ok(text):
        return

    picked = await _video_info(await _random_bvids())
    if picked is None:
        await helpers.send_sticker(ctx, "迪拉熊不准你看！", "block.png")
        return
    bvid, info = picked
    title = str(info.get("title") or "视频标题")
    desc = str(info.get("desc") or "")
    pic_url = str(info.get("pic") or "")
    video_url = f"https://www.bilibili.com/video/{bvid}/"

    if ctx.is_group:
        await _send_link(ctx, title, desc, pic_url, video_url)
    else:
        await _send_card_or_link(ctx, title, desc, pic_url, video_url)

    now = helpers.local_now()
    key = ctx.group_openid or ctx.openid
    group = helpers.hit_rate_limit(groups, key, now)
    await helpers.update_ranking(ctx.user_id, "video")
    await ctx.send.text(await helpers.reward_text(ctx.user_id))

    if len(group) > helpers.LIMIT_TIMES:
        await ctx.send.text("迪拉熊提醒你：注意不要过度刷屏，给别人带来困扰mai~")
