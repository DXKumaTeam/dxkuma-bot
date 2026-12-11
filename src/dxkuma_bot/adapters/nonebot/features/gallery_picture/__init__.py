from __future__ import annotations

import asyncio
import io
import random
import re

from dxkuma_bot.adapters.http.renderer import render_client
from dxkuma_bot.adapters.nonebot.send import (
    action_button,
    image_line,
    inline_image,
    scaled_size,
)
from dxkuma_bot.adapters.storage import upload_bytes
from dxkuma_bot.application import commands
from dxkuma_bot.application.payload import Payload
from dxkuma_bot.application.registry import Entry, Scene
from dxkuma_bot.config import settings

from . import helpers

RAND_PIC = Entry(
    id="gallery.picture",
    title="随机迪拉熊色图",
    aliases=(
        r"(?:随机)?(?:迪拉熊|dlx)(?:色图|涩图|st|nsfw)?",
        r"(?:色图|涩图|st|nsfw)?",
    ),
    scenes=frozenset({Scene.GROUP}),
    bypass_prefix=True,
    panel=True,
    panel_text="随机迪拉熊",
)

groups: dict[str, list] = {}


def caption_data(item_id: str, like_count: int, thumbnail_url: str, nsfw: bool) -> dict:
    return {
        "itemId": item_id,
        "likeCount": like_count,
        "thumbnailUrl": thumbnail_url,
        "nsfw": nsfw,
    }


def _direct_markdown(content: bytes, alt: str, url: str) -> str:
    try:
        with helpers.PILImage.open(io.BytesIO(content)) as image:
            width, height = scaled_size(*image.size)
    except Exception:
        return image_line(alt, url, 320, 320)
    return image_line(alt, url, width, height)


def _pick_picture(path) -> bytes | None:
    files = helpers.list_pictures(path)
    if not files:
        return None
    for _ in range(3):
        candidate = random.choice(files)
        if helpers.check_image(candidate):
            return candidate.read_bytes()
    return None


@commands.command(RAND_PIC)
async def _random_picture(ctx, params) -> None:  # type: ignore[no-untyped-def]
    if ctx.group_id is None:
        return
    text = ctx.event.get_plaintext().strip()
    if not helpers.picture_text_ok(text):
        return
    if not helpers.pinyin_matches(text, helpers.PICTURE_PINYIN):
        return

    count_type = "sfw"
    path = helpers.SFW_DIR
    if re.search(r"(?:色图|涩图|st|nsfw)", text, re.IGNORECASE):
        count_type = "nsfw"
        path = helpers.NSFW_DIR

    if count_type == "nsfw" and not settings.nsfw_allowed:
        await helpers.send_sticker(ctx, "迪拉熊不准你看！", "block.png")
        return

    content = await asyncio.to_thread(_pick_picture, path)
    if content is None:
        await helpers.send_sticker(ctx, "迪拉熊不准你看！", "block.png")
        return

    value = helpers.item_id(content)
    # 渲染服务拉取不到 qqbot-media 协议，缩略图仍用公网 S3；消息内联再走平台素材。
    url = await upload_bytes(content, "gallery")
    poll = await helpers.poll_count(value)
    data = caption_data(value, poll, url, count_type == "nsfw")
    try:
        rendered = await render_client.render("gallery-caption", data, scene="group")
        markdown = await inline_image(rendered.content, value)
    except Exception:
        markdown = _direct_markdown(content, value, url)

    payload = Payload.create(
        scene=ctx.scene,
        menu="page.gallery",
        action="like",
        args={"item_id": value},
        uid=ctx.user_id,
    )
    button = action_button("👍点赞", payload, uid=ctx.openid)
    message_id = await ctx.send.send(markdown=markdown, keyboard_rows=[[button]])
    if message_id:
        await helpers.register_message(ctx.group_id, message_id, value)

    now = helpers.local_now()
    group = helpers.hit_rate_limit(groups, ctx.group_openid or "", now)
    await helpers.update_ranking(ctx.user_id, count_type)
    await ctx.send.text(await helpers.reward_text(ctx.user_id))

    if len(group) > helpers.LIMIT_TIMES:
        if count_type == "sfw":
            reminder = "迪拉熊提醒你：注意不要过度刷屏，给别人带来困扰mai~"
        else:
            reminder = "哼哼，迪拉熊的魅力这么大嘛，但是也要注意节制mai~"
        await ctx.send.text(reminder)
