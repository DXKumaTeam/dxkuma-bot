from __future__ import annotations

from nonebot import on_message, on_notice
from nonebot.adapters.qq import Bot, Event
from nonebot.adapters.qq.event import InteractionCreateEvent
from nonebot_plugin_uninfo import Uninfo

from dxkuma_bot.adapters.db import models as models
from dxkuma_bot.application import actions, commands, menus
from dxkuma_bot.application.registry import Button, Entry, MenuPage, Scene, registry


def _register_root_pages() -> None:
    if registry.page_by_id("root.group"):
        return
    registry.page(
        MenuPage(
            id="root.group",
            title="迪拉熊 · 主菜单",
            scenes=frozenset({Scene.GROUP}),
            buttons=(
                Button(action="open", label="成绩工具", args={"page": "page.maimai"}),
                Button(action="open", label="图库", args={"page": "page.gallery"}),
                Button(action="open", label="机厅", args={"page": "page.queue"}),
                Button(action="open", label="猜歌", args={"page": "page.wordle"}),
                Button(action="open", label="设置", args={"page": "page.settings"}),
                Button(action="open", label="信息", args={"page": "page.info"}),
                Button(action="enter", label="绑定", enter_text="绑定"),
            ),
        )
    )
    registry.page(
        MenuPage(
            id="root.c2c",
            title="迪拉熊 · 主菜单",
            scenes=frozenset({Scene.C2C}),
            buttons=(
                Button(action="open", label="成绩工具", args={"page": "page.maimai"}),
                Button(action="enter", label="绑定", enter_text="绑定"),
                Button(action="open", label="设置", args={"page": "page.settings"}),
                Button(action="open", label="信息", args={"page": "page.info"}),
            ),
        )
    )


_register_root_pages()

_ROOT = Entry(
    id="menu.root",
    title="主菜单",
    aliases=(r"help", r"指令", r"帮助", r"菜单"),
    bypass_prefix=True,
    panel=True,
)


@commands.command(_ROOT)
async def _root(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await menus.open_root(ctx)


async def _rule(event: Event) -> bool:
    text = event.get_plaintext().strip()
    if not text:
        return False
    scene = Scene.GROUP if "Group" in type(event).__name__ else Scene.C2C
    return commands.find_intent(text, scene=scene, to_me=event.is_tome()) is not None


_dispatcher = on_message(rule=_rule, priority=10, block=True)


@_dispatcher.handle()
async def _dispatch(bot: Bot, event: Event, session: Uninfo) -> None:
    ctx = await commands.build_ctx(bot, session, event)
    await commands.dispatch(ctx, event.get_plaintext().strip(), to_me=event.is_tome())


_interaction = on_notice(
    rule=lambda event: isinstance(event, InteractionCreateEvent),
    priority=5,
    block=False,
)


@_interaction.handle()
async def _on_interaction(
    bot: Bot, event: InteractionCreateEvent, session: Uninfo
) -> None:
    button_id = event.data.resolved.button_id
    if not button_id or not button_id.startswith("menu:"):
        return
    await bot.put_interaction(interaction_id=event.id, code=0)
    ctx = await commands.build_ctx(bot, session, event)
    try:
        await actions.handle_button(ctx, button_id)
    except actions.NoSuchAction:
        await ctx.send.text("这个按钮还没有接上功能呢~")
