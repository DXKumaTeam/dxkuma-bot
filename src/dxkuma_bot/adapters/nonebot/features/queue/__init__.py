from __future__ import annotations

import re
from datetime import UTC, datetime

from nonebot import on_message
from nonebot.adapters.qq import Bot, Event
from nonebot_plugin_uninfo import Uninfo

from dxkuma_bot.adapters.db import repo as behavior
from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.nonebot.ctx import Ctx
from dxkuma_bot.adapters.nonebot.send import enter_button, escape_markdown
from dxkuma_bot.application import actions, commands, menus
from dxkuma_bot.application.registry import (
    Button,
    Entry,
    MenuPage,
    Param,
    Scene,
    registry,
)

from . import database as arcades
from .panel import (
    STICKER_DIR,
    command_rows,
    count_rows,
    panel_text,
    send_panel,
    send_sticker,
)

REGISTER_ERROR = "机厅名不能是空的，试试“注册机厅”+机厅名mai~"
BIND_ERROR = "机厅名不能是空的，试试“绑定机厅”+机厅名mai~"
UNBIND_ERROR = "机厅名不能是空的，试试“解绑机厅”+机厅名mai~"
SEARCH_ERROR = "机厅名不能是空的，试试“搜索机厅”+机厅名mai~"
ADD_NAME_ERROR = (
    "要写清楚机厅全名和别名，中间用空格隔开才行，比如“添加别名XX机厅 小X”mai~"
)
ADD_ALIAS_ERROR = "别名不能是空的，试试“添加别名”+机厅全名+空格+别名mai~"
REMOVE_NAME_ERROR = (
    "要写清楚机厅全名和别名，中间用空格隔开才行，比如“删除别名XX机厅 小X”mai~"
)
REMOVE_ALIAS_ERROR = "别名不能是空的，试试“删除别名”+机厅全名+空格+别名mai~"

NOT_BOUND = (
    "迪拉熊没有在绑定过的机厅中找到这家机厅呢，"
    "可以试试发送“机厅有几卡”进行查询mai~"
)
NO_ARCADE = "迪拉熊没有找到这家机厅mai~"
ALREADY_BOUND = "迪拉熊已经帮你绑定过这家机厅了呢，可以试试发送“机厅有几卡”进行查询mai~"
MANY = "结果太多啦，缩小范围再试试吧~"

registry.page(
    MenuPage(
        id="page.queue",
        title="机厅状态",
        parent="root.group",
        scenes=frozenset({Scene.GROUP}),
        buttons=(
            Button(action="status", label="机厅状态"),
            Button(action="enter", label="绑定机厅", enter_text="绑定机厅 "),
            Button(action="enter", label="注册机厅", enter_text="注册机厅 "),
            Button(action="enter", label="搜索机厅", enter_text="搜索机厅 "),
            Button(action="enter", label="解绑机厅", enter_text="解绑机厅 "),
            Button(action="enter", label="添加别名", enter_text="添加别名 "),
            Button(action="enter", label="删除别名", enter_text="删除别名 "),
            Button(action="count.add", label="计数+1"),
            Button(action="count.sub", label="计数-1"),
            menus.nav_button("返回", "root.group"),
        ),
    )
)

LIST_RE = re.compile(r"(?:几[人卡]?|多少[人卡]|jr?)$", re.IGNORECASE)
CHANGE_RE = re.compile(r"\d[人卡]?$")
BARE_LIST = frozenset({"ck", "pk", "查卡", "排卡"})
LIST_SUFFIXES = ("多少人", "多少卡", "几人", "几卡", "多少", "几", "jr", "j")
ACTION_CHARS = "加减为＋－＝+-="


def parse_list_prefix(text: str) -> str | None:
    for suffix in LIST_SUFFIXES:
        if text.casefold().endswith(suffix):
            prefix = text[: -len(suffix)].rstrip()
            if prefix.endswith("有"):
                prefix = prefix[:-1].rstrip()
            return prefix
    return None


def parse_change(text: str) -> tuple[str, str, int] | None:
    if text.endswith(("人", "卡")):
        text = text[:-1].rstrip()
    end = len(text)
    start = end
    while start > 0 and text[start - 1].isdigit():
        start -= 1
    if start == end:
        return None
    num = int(text[start:end])
    word_part = text[:start].rstrip()
    action_str = word_part[-1:] if word_part else None
    if action_str and action_str in ACTION_CHARS:
        word = word_part[:-1].rstrip()
    else:
        action_str = None
        word = word_part
    match action_str:
        case "加" | "＋" | "+":
            action = "add"
        case "减" | "－" | "-":
            action = "reduce"
        case "为" | "＝" | "=" | None:
            action = "set"
        case _:
            return None
    if not word and action != "set":
        return None
    return word, action, num


async def _suggest(ctx: Ctx, text: str, label: str, command: str) -> None:
    rows = [[enter_button(label, command)]]
    path = STICKER_DIR / "struggle.png"
    if path.is_file():
        await ctx.send.send(
            markdown=escape_markdown(text), image=path, keyboard_rows=rows
        )
    else:
        await ctx.send.send(
            markdown=escape_markdown(text), keyboard_rows=rows
        )


async def _send_arcades(ctx: Ctx, ids: list[str]) -> None:
    async with session_scope() as db:
        arcade_list = await arcades.get_arcades(db, ids)
    if not arcade_list:
        await send_sticker(ctx, NO_ARCADE, "struggle.png")
        return
    await send_panel(ctx, arcade_list)


@commands.command(
    Entry(
        id="queue.registering",
        title="注册机厅",
        aliases=(r"注册机厅",),
        params=(Param("name", r"[^\r\n]{1,128}", error=REGISTER_ERROR),),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
        panel=True,
        panel_text="注册机厅",
    )
)
async def _registering(ctx, params) -> None:  # type: ignore[no-untyped-def]
    group_id = ctx.group_id
    if group_id is None:
        return
    name = params["name"]
    async with session_scope() as db:
        arcade_id = await arcades.create(db, name)
        if arcade_id is None:
            await _suggest(
                ctx,
                f"这家机厅已经创建过了呢，可以试试发送“绑定机厅{name}”进行绑定mai~",
                f"绑定{name}",
                f"绑定机厅{name}",
            )
            return
        if not await arcades.bind(db, group_id, arcade_id):
            await send_sticker(
                ctx,
                f"迪拉熊帮你创建了这家机厅，但是绑定失败了，可以试试发送“绑定机厅{name}”"
                "进行绑定mai~",
                "struggle.png",
            )
            return
    await ctx.send.text("迪拉熊帮你创建并绑定了这家机厅mai~")


@commands.command(
    Entry(
        id="queue.binding",
        title="绑定机厅",
        aliases=(r"绑定机厅",),
        params=(Param("name", r"[^\r\n]{1,128}", error=BIND_ERROR),),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
        panel=True,
        panel_text="绑定机厅",
    )
)
async def _binding(ctx, params) -> None:  # type: ignore[no-untyped-def]
    group_id = ctx.group_id
    if group_id is None:
        return
    name = params["name"]
    async with session_scope() as db:
        arcade_id = await arcades.get_arcade_id(db, name)
        if arcade_id is None:
            await _suggest(
                ctx,
                f"迪拉熊没有找到这家机厅呢，可以试试发送“搜索机厅{name}”进行查询mai~",
                f"搜索{name}",
                f"搜索机厅{name}",
            )
            return
        if not await arcades.bind(db, group_id, arcade_id):
            await send_sticker(ctx, ALREADY_BOUND, "struggle.png")
            return
    await ctx.send.text("迪拉熊帮你绑定了这家机厅mai~")


@commands.command(
    Entry(
        id="queue.unbinding",
        title="解绑机厅",
        aliases=(r"解绑机厅",),
        params=(Param("word", r"[^\r\n]{1,128}", error=UNBIND_ERROR),),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
        panel=True,
        panel_text="解绑机厅",
    )
)
async def _unbinding(ctx, params) -> None:  # type: ignore[no-untyped-def]
    group_id = ctx.group_id
    if group_id is None:
        return
    word = params["word"]
    async with session_scope() as db:
        matches = await arcades.search_bound(db, group_id, word)
        if not matches:
            await send_sticker(ctx, NOT_BOUND, "struggle.png")
            return
        if len(matches) > 1:
            await send_sticker(ctx, MANY, "struggle.png")
            return
        if not await arcades.unbind(db, group_id, matches[0]):
            await send_sticker(ctx, NOT_BOUND, "struggle.png")
            return
    await ctx.send.text("迪拉熊帮你解绑了这家机厅mai~")


@commands.command(
    Entry(
        id="queue.search",
        title="搜索机厅",
        aliases=(r"搜索机厅",),
        params=(Param("word", r"[^\r\n]{1,128}", error=SEARCH_ERROR),),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
        panel=True,
        panel_text="搜索机厅",
    )
)
async def _search(ctx, params) -> None:  # type: ignore[no-untyped-def]
    if ctx.group_id is None:
        return
    word = params["word"]
    async with session_scope() as db:
        ids = await arcades.fuzzy_search(db, word)
        found = await arcades.get_arcades(db, ids)
    if not found:
        await send_sticker(ctx, NO_ARCADE, "struggle.png")
        return
    lines = ["迪拉熊找到了这些机厅——", ""]
    for arcade in found:
        line = arcade["name"]
        if arcade["aliases"]:
            line += f"\r\n别名：{'、'.join(arcade['aliases'])}"
        lines.append(line)
        lines.append("")
    await ctx.send.send(markdown=escape_markdown("\r\n".join(lines).rstrip()))


@commands.command(
    Entry(
        id="queue.add_alias",
        title="添加别名",
        aliases=(r"添加别[名称]",),
        params=(
            Param("name", r"[^\r\n]{1,128}?(?=\s)", error=ADD_NAME_ERROR),
            Param("alias", r"[^\r\n]{1,128}", error=ADD_ALIAS_ERROR),
        ),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
        panel=True,
        panel_text="添加别名",
    )
)
async def _add_alias(ctx, params) -> None:  # type: ignore[no-untyped-def]
    group_id = ctx.group_id
    if group_id is None:
        return
    name = params["name"]
    alias = params["alias"]
    async with session_scope() as db:
        arcade_id = await arcades.get_arcade_id(db, name)
        if arcade_id is None:
            await send_sticker(ctx, NOT_BOUND, "struggle.png")
            return
        if arcade_id not in await arcades.bound_ids(db, group_id):
            await send_sticker(ctx, NOT_BOUND, "struggle.png")
            return
        if not await arcades.add_alias(db, arcade_id, alias):
            await send_sticker(
                ctx, "迪拉熊已经帮你添加过这个别名了mai~", "struggle.png"
            )
            return
    await ctx.send.text("迪拉熊帮你添加了这个别名mai~")


@commands.command(
    Entry(
        id="queue.remove_alias",
        title="删除别名",
        aliases=(r"删除别[名称]",),
        params=(
            Param("name", r"[^\r\n]{1,128}?(?=\s)", error=REMOVE_NAME_ERROR),
            Param("alias", r"[^\r\n]{1,128}", error=REMOVE_ALIAS_ERROR),
        ),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
        panel=True,
        panel_text="删除别名",
    )
)
async def _remove_alias(ctx, params) -> None:  # type: ignore[no-untyped-def]
    group_id = ctx.group_id
    if group_id is None:
        return
    name = params["name"]
    alias = params["alias"]
    async with session_scope() as db:
        arcade_id = await arcades.get_arcade_id(db, name)
        if arcade_id is None:
            await send_sticker(ctx, NOT_BOUND, "struggle.png")
            return
        if arcade_id not in await arcades.bound_ids(db, group_id):
            await send_sticker(ctx, NOT_BOUND, "struggle.png")
            return
        if not await arcades.remove_alias(db, arcade_id, alias):
            await _suggest(
                ctx,
                f"迪拉熊没有找到这个别名呢，可以试试发送“搜索机厅{alias}”进行查询mai~",
                f"搜索{alias}",
                f"搜索机厅{alias}",
            )
            return
    await ctx.send.text("迪拉熊帮你删除了这个别名mai~")


async def _list_count(ctx: Ctx, text: str) -> bool:
    group_id = ctx.group_id
    if group_id is None:
        return False
    prefix: str | None = (
        "" if text.casefold() in BARE_LIST else parse_list_prefix(text)
    )
    if prefix is None:
        return False
    async with session_scope() as db:
        if prefix and prefix.casefold() not in ("机厅", "jt", "看看"):
            ids = await arcades.search_bound(db, group_id, prefix)
            if len(ids) != 1:
                return False
        else:
            ids = await arcades.bound_ids(db, group_id)
        if not ids:
            return False
        arcade_list = await arcades.get_arcades(db, ids)
    if not arcade_list:
        return False
    await ctx.send.send(markdown=escape_markdown(panel_text(arcade_list)))
    return True


async def _change_count(ctx: Ctx, text: str) -> bool:
    group_id = ctx.group_id
    if group_id is None:
        return False
    parsed = parse_change(text)
    if parsed is None:
        return False
    word, action, num = parsed
    async with session_scope() as db:
        if word:
            matches = await arcades.search_bound(db, group_id, word)
            if len(matches) != 1:
                return False
            arcade_id = matches[0]
        else:
            ids = await arcades.bound_ids(db, group_id)
            if len(ids) != 1:
                return False
            arcade_id = ids[0]
        arcade = await arcades.do_action(
            db,
            arcade_id,
            action,
            group_id,
            ctx.user_id,
            datetime.now(UTC),
            num,
        )
    if not arcade:
        return False
    await ctx.send.text(
        f"迪拉熊帮你把{arcade['name']}的卡数改成了{arcade['count']}mai~"
    )
    return True


async def _count_rule(event: Event) -> bool:
    text = event.get_plaintext().strip()
    return bool(
        LIST_RE.search(text)
        or CHANGE_RE.search(text)
        or text.casefold() in BARE_LIST
    )


_count_handler = on_message(
    rule=_count_rule, priority=2**8, block=False
)


@_count_handler.handle()
async def _on_count(bot: Bot, event: Event, session: Uninfo) -> None:
    text = event.get_plaintext().strip()
    ctx = await commands.build_ctx(bot, session, event)
    if CHANGE_RE.search(text):
        done = await _change_count(ctx, text)
        subcommand = "change_count"
    else:
        done = await _list_count(ctx, text)
        subcommand = "list_count"
    if done:
        async with session_scope() as db:
            await behavior.log_behavior(
                db, ctx.user_id, "queue", subcommand, text
            )


async def _resolve_arcade(ctx: Ctx, args: dict) -> str | None:
    group_id = ctx.group_id
    if group_id is None:
        return None
    async with session_scope() as db:
        arcade_id = args.get("arcade_id")
        if arcade_id:
            if arcade_id in await arcades.bound_ids(db, group_id):
                return str(arcade_id)
            return None
        ids = await arcades.bound_ids(db, group_id)
    if len(ids) == 1:
        return ids[0]
    if not ids:
        await _suggest(
            ctx,
            "本群还没有绑定机厅呢，发送“绑定机厅”+机厅名试试mai~",
            "绑定机厅",
            "绑定机厅 ",
        )
    else:
        await ctx.send.text(
            "本群绑定了多家机厅，报数时带上机厅名吧，比如“XX机厅+1”mai~"
        )
    return None


async def _button_change(ctx: Ctx, args: dict, action: str) -> None:
    arcade_id = await _resolve_arcade(ctx, args)
    if arcade_id is None:
        return
    async with session_scope() as db:
        arcade = await arcades.do_action(
            db,
            arcade_id,
            action,
            ctx.group_id or 0,
            ctx.user_id,
            datetime.now(UTC),
            1,
        )
    if arcade:
        await ctx.send.text(
            f"迪拉熊帮你把{arcade['name']}的卡数改成了{arcade['count']}mai~"
        )


async def _show_status(ctx: Ctx) -> None:
    if ctx.group_id is None:
        return
    async with session_scope() as db:
        ids = await arcades.bound_ids(db, ctx.group_id)
    if not ids:
        await _suggest(
            ctx,
            "本群还没有绑定机厅呢，发送“绑定机厅”+机厅名试试mai~",
            "绑定机厅",
            "绑定机厅 ",
        )
        return
    await _send_arcades(ctx, ids)
    rows = command_rows() + count_rows(ctx)
    await ctx.send.send(
        markdown=escape_markdown("也可以直接报数，比如“XX机厅+1”mai~"),
        keyboard_rows=rows,
    )


@menus.on_open("page.queue")
async def _open_page(ctx: Ctx) -> None:
    await _show_status(ctx)


@actions.action("page.queue", "status")
async def _status_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _show_status(ctx)


@actions.action("page.queue", "count.add")
async def _add_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _button_change(ctx, payload.args, "add")


@actions.action("page.queue", "count.sub")
async def _sub_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _button_change(ctx, payload.args, "reduce")
