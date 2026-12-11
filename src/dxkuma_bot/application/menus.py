from __future__ import annotations

from collections.abc import Awaitable, Callable

from dxkuma_bot.adapters.http.renderer import render_client
from dxkuma_bot.adapters.nonebot.ctx import Ctx
from dxkuma_bot.adapters.nonebot.send import (
    action_button,
    enter_button,
    escape_markdown,
    inline_image,
    link_button,
)
from dxkuma_bot.application.payload import Payload
from dxkuma_bot.application.registry import Button, ButtonKind, MenuPage, registry
from dxkuma_bot.config import settings

ROOT_PAGES = {"group": "root.group", "c2c": "root.c2c"}
ROWS = 5

OpenHandler = Callable[[Ctx], Awaitable[None]]

open_handlers: dict[str, OpenHandler] = {}


def on_open(page_id: str):
    def wrap(func: OpenHandler) -> OpenHandler:
        open_handlers[page_id] = func
        return func

    return wrap


def prefix_for(scene: str) -> str:
    if scene == "group" and settings.command_start_set:
        return f"{sorted(settings.command_start_set)[0]} "
    return ""


def _to_button(ctx: Ctx, page: MenuPage, button: Button) -> object:
    if button.kind == ButtonKind.LINK and button.url:
        return link_button(button.label, button.url)
    if button.kind == ButtonKind.ENTER and button.enter_text:
        return enter_button(button.label, prefix_for(ctx.scene) + button.enter_text)
    payload = Payload.create(
        scene=ctx.scene,
        menu=page.id,
        action=button.action,
        args=button.args,
        uid=ctx.user_id,
    )
    return action_button(
        button.label,
        payload,
        uid=ctx.openid,
        style=button.style,
        mutex=button.mutex,
        visited_label=button.visited_label,
        modal=button.modal,
    )


def buttons_for(ctx: Ctx, page: MenuPage) -> list[list]:
    rows: list[list] = []
    row: list = []
    for button in page.buttons:
        row.append(_to_button(ctx, page, button))
        if len(row) == ROWS:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return rows


def poster_data(title: str, scene: str) -> dict:
    return {"title": title, "scene": scene}


async def open_page(ctx: Ctx, page_id: str) -> None:
    if ctx.scene == "c2c" and registry.page_by_id(f"{page_id}.c2c"):
        page_id = f"{page_id}.c2c"
    page = registry.page_by_id(page_id)
    if page is None:
        await ctx.send.text("找不到这个页面呢~")
        return
    rows = buttons_for(ctx, page)
    try:
        rendered = await render_client.render(
            "menu-poster",
            poster_data(page.title, ctx.scene),
            cache_key=f"poster:{page.id}:{ctx.scene}",
            scene=ctx.scene,
        )
        body = await inline_image(rendered.content, page.title)
    except Exception:
        body = escape_markdown(page.title)
    if ctx.display_name:
        body += "\r\n" + escape_markdown(f"{ctx.display_name}，想做什么mai~")
    await ctx.send.send(markdown=body, keyboard_rows=rows, at_sender=True)
    hook = open_handlers.get(page.id)
    if hook is not None:
        await hook(ctx)


async def open_root(ctx: Ctx) -> None:
    page_id = ROOT_PAGES.get(ctx.scene)
    if page_id:
        await open_page(ctx, page_id)
    else:
        await ctx.send.text("主菜单还没配置好呢~")


def nav_button(label: str, page_id: str) -> Button:
    return Button(action="open", label=label, args={"page": page_id})
