from __future__ import annotations

import contextlib

from nonebot import on_notice
from nonebot.adapters.qq import Bot, Event
from nonebot.adapters.qq.event import (
    FriendAddEvent,
    GroupAddRobotEvent,
    GroupMemberAddEvent,
    GroupMemberRemoveEvent,
)
from nonebot.exception import NoneBotException
from nonebot.rule import Rule
from PIL import Image as PILImage

from dxkuma_bot.adapters.db import repo
from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.nonebot.ctx import Ctx
from dxkuma_bot.adapters.nonebot.send import (
    SendContext,
    escape_markdown,
    image_line,
    scaled_size,
)
from dxkuma_bot.adapters.storage import MediaUnavailable, static_image_url
from dxkuma_bot.config import settings

from ..gallery_picture import helpers


def _ctx_for(bot: Bot, event: Event) -> Ctx:
    openid = event.get_user_id()
    group_openid = getattr(event, "group_openid", None)
    scene = "group" if group_openid else "c2c"
    send = SendContext(
        bot=bot,
        event=event,
        openid=openid,
        group_openid=group_openid,
        scene=scene,
    )
    return Ctx(
        bot=bot,
        event=event,
        scene=scene,
        openid=openid,
        group_openid=group_openid,
        user_id=0,
        group_id=None,
        send=send,
    )


async def _with_sticker(text: str, filename: str) -> str:
    path = helpers.REACTIONS / filename
    if not path.is_file():
        return escape_markdown(text)
    try:
        url = await static_image_url(path)
    except MediaUnavailable:
        return escape_markdown(text)
    with PILImage.open(path) as image:
        width, height = scaled_size(*image.size)
    line = image_line("表情", url, width, height)
    return f"{escape_markdown(text)}\r\n{line}"


async def _stored_name(openid: str) -> str:
    async with session_scope() as db:
        user = await repo.find_user_by_openid(db, openid)
        return user.display_name if user and user.display_name else ""


def _rule(event_type: type[Event]):
    async def _check(event: Event) -> bool:
        return isinstance(event, event_type)

    return Rule(_check)


def _special(event: Event) -> bool:
    group = getattr(event, "group_openid", None)
    special = settings.special_group_openid
    return bool(special and group == special)


_join = on_notice(rule=_rule(GroupMemberAddEvent), priority=1)
_leave = on_notice(rule=_rule(GroupMemberRemoveEvent), priority=1)
_added = on_notice(rule=_rule(GroupAddRobotEvent), priority=1)
_friend = on_notice(rule=_rule(FriendAddEvent), priority=1)


@_join.handle()
async def _on_join(bot: Bot, event: GroupMemberAddEvent) -> None:
    if event.get_user_id() == bot.self_id:
        return
    name = await _stored_name(event.get_user_id())
    who = f"{name}" if name else ""
    if _special(event):
        prefix = "恭喜"
        suffix = f"{who}发现了迪拉熊宝藏地带，发送“dlxhelp”试一下吧~"
    else:
        prefix = "欢迎"
        suffix = f"{who}加入本群，发送“dlxhelp”和迪拉熊一起玩吧~"
    ctx = _ctx_for(bot, event)
    markdown = await _with_sticker(prefix + suffix, "welcome.png")
    with contextlib.suppress(NoneBotException):
        await ctx.send.send(markdown=markdown)


@_leave.handle()
async def _on_leave(bot: Bot, event: GroupMemberRemoveEvent) -> None:
    if event.get_user_id() == bot.self_id:
        return
    name = await _stored_name(event.get_user_id())
    who = f"{name}" if name else ""
    text = (
        f"很遗憾，{who}离开了迪拉熊的小窝TAT"
        if _special(event)
        else f"{who}离开了迪拉熊TAT"
    )
    ctx = _ctx_for(bot, event)
    markdown = await _with_sticker(text, "bye.png")
    with contextlib.suppress(NoneBotException, RuntimeError):
        await ctx.send.send(markdown=markdown, at_sender=False)


@_added.handle()
async def _on_added(bot: Bot, event: GroupAddRobotEvent) -> None:
    text = (
        "你好，我是迪拉熊mai~"
        "把迪拉熊拉进来玩，想必是很喜欢迪拉熊吧，哼哼~"
        "只需要发送“dlxhelp”，就能知道怎么和迪拉熊一起玩了mai~"
    )
    ctx = _ctx_for(bot, event)
    markdown = await _with_sticker(text, "welcome.png")
    with contextlib.suppress(NoneBotException):
        await ctx.send.send(markdown=markdown)


@_friend.handle()
async def _on_friend(bot: Bot, event: FriendAddEvent) -> None:
    text = (
        "你好，我是迪拉熊mai~"
        "特意私聊迪拉熊，是因为迪拉熊的魅力太大了吗，哼哼~"
        "只需要发送“dlxhelp”，就能知道怎么和迪拉熊一起玩了mai~"
    )
    ctx = _ctx_for(bot, event)
    markdown = await _with_sticker(text, "welcome.png")
    with contextlib.suppress(NoneBotException):
        await ctx.send.send(markdown=markdown, at_sender=False)
