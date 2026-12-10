from __future__ import annotations

import random
import re

from dxkuma_bot.adapters.nonebot.features.gallery_picture import helpers
from dxkuma_bot.application import commands
from dxkuma_bot.application.registry import Entry, Scene
from dxkuma_bot.config import settings

_GROUP = frozenset({Scene.GROUP})

_PREFIX = (
    "(?:"
    + "|".join(
        re.escape(prefix)
        for prefix in sorted(settings.command_start_set, key=len, reverse=True)
    )
    + ")?"
)
ROLL_BODY = r"(?:迪拉熊|dlx)[^\r\n]{0,512}是[^\r\n]{1,256}还是[^\r\n]"
ROLL_FULL = re.compile(_PREFIX + ROLL_BODY, re.IGNORECASE)
ROLL_LIST = re.compile(r"(?<=是)([^\r\n]{1,256}?)(?=还|$)")

cao_reactions = {
    1: "变态！！！",
    2: "走开！！！",
    3: "离迪拉熊远点！！！",
    4: "迪拉熊不跟你玩了！",
    5: "小心迪拉熊吃光你的绝赞！",
    6: "小心迪拉熊吃光你的星星！",
    7: "你不可以这样对迪拉熊！",
    8: "迪拉熊再也不理你了，哼！",
    9: "没把白xx AP就别想！",
    10: "……你会对迪拉熊负责的，对吗？",
}
poke_reactions = {
    1: "不可以戳迪拉熊的屁股啦~",
    2: "你怎么可以戳迪拉熊的屁股！",
    3: "为什么要戳迪拉熊的屁股呢？",
    4: "再戳迪拉熊的屁股就不跟你玩了！",
    5: "你再戳下试试！",
    6: "讨厌啦~不要戳迪拉熊的屁股啦~",
    7: "你觉得戳迪拉熊的屁股很好玩吗？",
    8: "不要再戳迪拉熊的屁股啦！",
    9: "迪拉熊懂你的意思~",
    10: "再戳迪拉熊就跟你绝交！",
}


@commands.command(
    Entry(
        id="conversation.cao",
        title="香草迪拉熊",
        aliases=(r"(?:[^\r\n]{2}|xc)(?:迪拉熊|dlx)",),
        scenes=_GROUP,
        bypass_prefix=True,
    )
)
async def _cao(ctx, params) -> None:  # type: ignore[no-untyped-def]
    if ctx.group_id is None:
        return
    text = ctx.event.get_plaintext()
    if not helpers.pinyin_matches(text, helpers.CAO_PINYIN):
        return
    weights = [0.11] * 9 + [0.01]
    number = random.choices(range(1, 11), weights=weights)[0]
    sticker = "poor.png" if number == 10 else "conflict.png"
    await helpers.send_sticker(ctx, cao_reactions[number], sticker)


@commands.command(
    Entry(
        id="conversation.likeu",
        title="我喜欢你",
        aliases=(r"(?:我喜欢你|wxhn)",),
        scenes=_GROUP,
        bypass_prefix=True,
    )
)
async def _likeu(ctx, params) -> None:  # type: ignore[no-untyped-def]
    if ctx.group_id is None:
        return
    await helpers.send_sticker(ctx, "迪拉熊也喜欢你mai~❤️", "likeu.png")


@commands.command(
    Entry(
        id="conversation.roll",
        title="帮我选",
        aliases=(
            ROLL_BODY,
            r"[^\r\n]{0,512}是[^\r\n]{1,256}还是[^\r\n]",
        ),
        scenes=_GROUP,
        bypass_prefix=True,
    )
)
async def _roll(ctx, params) -> None:  # type: ignore[no-untyped-def]
    if ctx.group_id is None:
        return
    text = ctx.event.get_plaintext().strip()
    if ROLL_FULL.match(text) is None:
        return
    roll_list = ROLL_LIST.findall(text)
    if not roll_list:
        return
    if len(set(roll_list)) == 1:
        await helpers.send_sticker(ctx, "就一个选项要迪拉熊怎么选mai~", "struggle.png")
        return
    output = random.choice(roll_list)
    await helpers.send_sticker(ctx, f"迪拉熊建议你选择“{output}”mai~", "idea.png")


@commands.command(
    Entry(
        id="conversation.cum",
        title="cum",
        aliases=(r"cum",),
        scenes=_GROUP,
        bypass_prefix=True,
    )
)
async def _cum(ctx, params) -> None:  # type: ignore[no-untyped-def]
    if ctx.group_id is None:
        return
    nsfw = settings.nsfw_allowed and random.random() < 0.9
    sticker = "cum_nsfw.png" if nsfw else "cum.png"
    await helpers.send_sticker(ctx, "", sticker)


@commands.command(
    Entry(
        id="conversation.snack",
        title="绝赞",
        aliases=(r"(?:绝赞[给请]你吃|[给请]你吃绝赞)",),
        scenes=_GROUP,
        bypass_prefix=True,
    )
)
async def _snack(ctx, params) -> None:  # type: ignore[no-untyped-def]
    if ctx.group_id is None:
        return
    await helpers.send_sticker(ctx, "谢谢你的绝赞mai~", "snack.png")


@commands.command(
    Entry(
        id="conversation.poke",
        title="戳一戳",
        aliases=(r"(?:戳一戳|戳迪拉熊|戳一下迪拉熊)",),
        scenes=_GROUP,
        bypass_prefix=True,
    )
)
async def _poke(ctx, params) -> None:  # type: ignore[no-untyped-def]
    if ctx.group_id is None:
        return
    weights = [0.1125] * 8 + [0.05, 0.05]
    number = random.choices(range(1, 11), weights=weights)[0]
    sticker = helpers.POKE_EMOJIS / f"{number - 1}.png"
    await helpers.send_sticker_file(ctx, poke_reactions[number], sticker)
