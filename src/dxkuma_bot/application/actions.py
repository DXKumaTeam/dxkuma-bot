from __future__ import annotations

from collections.abc import Awaitable, Callable

from dxkuma_bot.adapters.nonebot.ctx import Ctx
from dxkuma_bot.application.payload import ExpiredPayload, Payload, PayloadError
from dxkuma_bot.config import settings

ActionHandler = Callable[[Ctx, Payload], Awaitable[None]]

handlers: dict[tuple[str, str], ActionHandler] = {}
admin_actions: set[tuple[str, str]] = set()


def action(menu: str, name: str, *, admin: bool = False):
    def wrap(func: ActionHandler) -> ActionHandler:
        handlers[(menu, name)] = func
        if admin:
            admin_actions.add((menu, name))
        return func

    return wrap


class NoSuchAction(Exception):
    pass


async def handle_button(ctx: Ctx, button_id: str) -> None:
    try:
        payload = Payload.decode(
            button_id.removeprefix("menu:"), settings.payload_hmac_key
        )
    except ExpiredPayload:
        payload = None
    except PayloadError:
        await ctx.send.text("这个按钮坏掉啦，重新发一次命令吧~")
        return
    if payload is None:
        await ctx.send.text("这个按钮过期啦，重新发一次命令吧~")
        return
    if payload.uid != ctx.user_id:
        await ctx.send.text("这个菜单是别人打开的哦，自己发一次命令吧~")
        return
    key = (payload.menu, payload.action)
    if key in admin_actions and not ctx.is_admin:
        await ctx.send.text("这个按钮只有管理员能用哦~")
        return
    if payload.action == "open":
        from dxkuma_bot.application import menus

        await menus.open_page(ctx, str(payload.args.get("page", "")))
        return
    handler = handlers.get(key)
    if handler is None:
        raise NoSuchAction(f"{key[0]}:{key[1]}")
    await handler(ctx, payload)
