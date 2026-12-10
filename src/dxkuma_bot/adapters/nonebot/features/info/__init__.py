from __future__ import annotations

from nonebot import get_driver
from nonebot.adapters.qq import Bot
from nonebot.adapters.qq.models import Menu, MenuItem

from dxkuma_bot.adapters.http import renderer
from dxkuma_bot.application import actions, commands, menus
from dxkuma_bot.application.registry import Button, Entry, MenuPage, Scene, registry
from dxkuma_bot.config import settings

registry.page(
    MenuPage(
        id="page.info",
        title="信息与帮助",
        parent="root.group",
        buttons=(
            Button(action="open", label="指令大全", args={"page": "page.help"}),
            Button(action="open", label="关于", args={"page": "page.about"}),
            Button(action="open", label="管理", args={"page": "page.admin"}),
            menus.nav_button("返回", "root.group"),
        ),
    )
)
registry.page(
    MenuPage(
        id="page.info.c2c",
        title="信息与帮助",
        parent="root.c2c",
        scenes=frozenset({Scene.C2C}),
        buttons=(
            Button(action="open", label="指令大全", args={"page": "page.help"}),
            Button(action="open", label="关于", args={"page": "page.about"}),
            menus.nav_button("返回", "root.c2c"),
        ),
    )
)
registry.page(
    MenuPage(
        id="page.about",
        title="迪拉熊",
        buttons=(menus.nav_button("返回", "page.info"),),
    )
)
registry.page(
    MenuPage(
        id="page.admin",
        title="管理",
        buttons=(
            Button(action="health", label="服务健康"),
            menus.nav_button("返回", "page.info"),
        ),
    )
)


def _help_page() -> MenuPage:
    buttons = [
        Button(action="enter", label=e.title, enter_text=f"{e.panel_text} ")
        for e in registry.entries()
        if e.panel and e.panel_text
    ][:24]
    buttons.append(menus.nav_button("返回", "page.info"))
    return MenuPage(id="page.help", title="指令大全", buttons=tuple(buttons))


@commands.command(
    Entry(
        id="menu.help",
        title="指令大全",
        aliases=(r"指令大全",),
        bypass_prefix=True,
        panel=True,
        panel_text="指令大全",
    )
)
async def _help(ctx, params) -> None:  # type: ignore[no-untyped-def]
    if registry.page_by_id("page.help") is None:
        registry.page(_help_page())
    await menus.open_page(ctx, "page.help")


@commands.command(
    Entry(
        id="menu.about",
        title="关于",
        aliases=(r"关于迪拉熊",),
        bypass_prefix=True,
        panel=True,
        panel_text="关于迪拉熊",
    )
)
async def _about(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await ctx.send.send(
        markdown="迪拉熊，来自启程区域的白色小熊，面向舞萌DX玩家~\r\n"
        "官网：https://www.dxkuma.bot"
    )


@commands.command(
    Entry(id="menu.admin", title="管理", aliases=(r"管理",), bypass_prefix=True)
)
async def _admin(ctx, params) -> None:  # type: ignore[no-untyped-def]
    if not ctx.is_admin:
        await ctx.send.text("只有管理员能进来哦~")
        return
    await menus.open_page(ctx, "page.admin")


@commands.command(
    Entry(id="menu.health", title="服务健康", aliases=(r"健康",), bypass_prefix=True)
)
async def _health(ctx, params) -> None:  # type: ignore[no-untyped-def]
    if not ctx.is_admin:
        await ctx.send.text("只有管理员能看哦~")
        return
    render_ok = await renderer.render_client.health()
    try:
        import httpx2

        async with httpx2.AsyncClient(timeout=2) as client:
            response = await client.get(f"{settings.lemonkuma_base_url}/healthz")
        lemon_ok = response.is_success
    except Exception:
        lemon_ok = False
    await ctx.send.text(
        f"renderer：{'正常' if render_ok else '异常'}\r\n"
        f"lemonkuma：{'正常' if lemon_ok else '异常'}"
    )


@actions.action("page.admin", "health", admin=True)
async def _health_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _health(ctx, {})


@get_driver().on_bot_connect
async def _register_panel(bot: Bot) -> None:
    items: list[MenuItem] = [
        MenuItem(name=e.title, type="send_message", send_message=f"dlx{e.panel_text}")
        for e in registry.entries()
        if e.panel and e.panel_text
    ]
    items.append(MenuItem(name="官网", type="link", link="https://www.dxkuma.bot/"))
    await bot.put_menu(menu=Menu(items=items[:10]))
