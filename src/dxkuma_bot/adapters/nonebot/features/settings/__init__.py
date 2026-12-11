from __future__ import annotations

import contextlib

from dxkuma_bot.adapters.db import repo
from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.http.lemonkuma import (
    ConsentRequired,
    LemonError,
    lemon_client,
)
from dxkuma_bot.adapters.http.renderer import render_client
from dxkuma_bot.adapters.nonebot.send import (
    enter_button,
    escape_markdown,
    inline_image,
)
from dxkuma_bot.application import actions, commands, menus
from dxkuma_bot.application.registry import (
    Button,
    ButtonKind,
    Entry,
    MenuPage,
    Param,
    Scene,
    registry,
)

from ..gallery_picture import helpers as stickers
from . import helpers as lxns

SPECS = {
    "plate": ("姓名框", "plate"),
    "frame": ("背景", "frame"),
    "icon": ("头像", "icon"),
}
ALIASES = {
    "plate": (r"(?:plate|看姓名框|姓名框)", r"s(?:et)?plate|设置?姓名框"),
    "frame": (r"(?:frame|看背景|背景)", r"s(?:et)?frame|设置?背景"),
    "icon": (r"(?:icon|看头像|头像)", r"s(?:et)?icon|设置?头像"),
}
MATCH_LIMIT = 25


def _item_param(label: str) -> Param:
    return Param(
        "item_name",
        r"\s*[^\r\n]{1,256}",
        required=False,
        error=f"后面要接上{label}的名字才行mai~",
    )


def _match(items: list[dict], word: str) -> list[dict]:
    folded = word.casefold()
    found = [item for item in items if item["name"] == word or item["id"] == word]
    if not found:
        found = [item for item in items if item["name"].casefold() == folded]
    if not found:
        found = [item for item in items if folded in item["name"].casefold()]
    return found


def picker_data(kind: str, selected: str, items: list[dict]) -> dict:
    return {
        "kind": kind,
        "selected": selected,
        "items": [
            {"id": item["id"], "name": item["name"], "imageUrl": item["url"]}
            for item in items
        ],
    }


async def _send_picker(ctx, kind: str, items: list[dict], heading: str) -> None:  # type: ignore[no-untyped-def]
    shown = items[:MATCH_LIMIT]
    rows: list[list] = []
    row: list = []
    for item in shown:
        label_text = (item["name"] or item["id"])[:10]
        command = menus.prefix_for(ctx.scene) + f"set{kind} {item['id']}"
        row.append(enter_button(label_text, command))
        if len(row) == 5:
            rows.append(row)
            row = []
    if row:
        rows.append(row)

    note = ""
    if len(items) > MATCH_LIMIT:
        note = f"（还有{len(items) - MATCH_LIMIT}个没显示，可以打名字精确找mai~）"
    async with session_scope() as db:
        config = await repo.get_config(db, ctx.user_id)
        selected = getattr(config, kind)
    data = picker_data(kind, selected, shown)
    try:
        rendered = await render_client.render(
            "setting-picker",
            data,
            cache_key=(
                f"setting-picker:{kind}:{selected}:"
                + ",".join(str(item["id"]) for item in shown)
            ),
            scene=ctx.scene,
        )
        markdown = await inline_image(rendered.content, heading)
    except Exception:
        lines = [heading]
        for item in shown:
            lines.append(
                f"{escape_markdown(item['name'])}（{escape_markdown(item['id'])}）"
            )
        if note:
            lines.append(note)
        markdown = escape_markdown("\r\n".join(lines))
    await ctx.send.send(markdown=markdown, keyboard_rows=rows)


async def _apply(ctx, kind: str, item: dict) -> None:  # type: ignore[no-untyped-def]
    label, field = SPECS[kind]
    async with session_scope() as db:
        config = await repo.get_config(db, ctx.user_id)
        setattr(config, field, item["id"])
    caption = f"迪拉熊帮你把{label}换成了{item['name']}mai~"
    preview = await lxns.download(item["url"])
    markdown = escape_markdown(caption)
    if preview is not None:
        with contextlib.suppress(Exception):
            markdown += "\r\n" + await inline_image(preview, label)
    await ctx.send.send(markdown=markdown)


async def _pick(ctx, kind: str, word: str) -> None:  # type: ignore[no-untyped-def]
    label = SPECS[kind][0]
    items = await lxns.fetch_collections(kind)
    if not word:
        await _send_picker(ctx, kind, items, f"迪拉熊的这些{label}——挑一个吧")
        return
    found = _match(items, word)
    if not found:
        await stickers.send_sticker(
            ctx, f"迪拉熊没有找到这个{label}mai~", "struggle.png"
        )
        return
    if len(found) == 1:
        await _apply(ctx, kind, found[0])
        return
    await _send_picker(ctx, kind, found, f"迪拉熊找到了这些{label}——")


async def _toggle(ctx, field: str, label: str, value: bool) -> None:  # type: ignore[no-untyped-def]
    async with session_scope() as db:
        config = await repo.get_config(db, ctx.user_id)
        setattr(config, field, value)
    state = "开启" if value else "关闭"
    await ctx.send.text(f"迪拉熊帮你更换好啦~（{label}现在是{state}）")


async def _set_source(ctx, source: str) -> None:  # type: ignore[no-untyped-def]
    async with session_scope() as db:
        config = await repo.get_config(db, ctx.user_id)
        same = config.source == source
        if not same:
            config.source = source
    if same:
        await stickers.send_sticker(ctx, "你已经在使用这个数据源了mai~", "struggle.png")
        return
    await ctx.send.text("迪拉熊帮你更换好啦~")


@commands.command(
    Entry(
        id="settings.plate",
        title="姓名框",
        aliases=ALIASES["plate"],
        params=(_item_param("姓名框"),),
        bypass_prefix=True,
        panel=True,
        panel_text="姓名框",
    )
)
async def _set_plate(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await _pick(ctx, "plate", params.get("item_name", "").strip())


@commands.command(
    Entry(
        id="settings.frame",
        title="背景",
        aliases=ALIASES["frame"],
        params=(_item_param("背景"),),
        bypass_prefix=True,
        panel=True,
        panel_text="背景",
    )
)
async def _set_frame(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await _pick(ctx, "frame", params.get("item_name", "").strip())


@commands.command(
    Entry(
        id="settings.icon",
        title="头像",
        aliases=ALIASES["icon"],
        params=(_item_param("头像"),),
        bypass_prefix=True,
        panel=True,
        panel_text="头像",
    )
)
async def _set_icon(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await _pick(ctx, "icon", params.get("item_name", "").strip())


@commands.command(
    Entry(
        id="settings.rating_on",
        title="开启定数分析",
        aliases=(r"(?:开启?|启用)[定分]数(?:分析|推荐)",),
        bypass_prefix=True,
    )
)
async def _rating_on(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await _toggle(ctx, "rating_tj", "定数分析", True)


@commands.command(
    Entry(
        id="settings.rating_off",
        title="关闭定数分析",
        aliases=(r"(?:关闭?|禁用)[定分]数(?:分析|推荐)",),
        bypass_prefix=True,
    )
)
async def _rating_off(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await _toggle(ctx, "rating_tj", "定数分析", False)


@commands.command(
    Entry(
        id="settings.allow_on",
        title="开启代查",
        aliases=(r"(?:开启?|启用|允许)代查",),
        bypass_prefix=True,
    )
)
async def _allow_on(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await _toggle(ctx, "allow_other", "代查", True)


@commands.command(
    Entry(
        id="settings.allow_off",
        title="关闭代查",
        aliases=(r"(?:关闭?|禁用|禁止)代查",),
        bypass_prefix=True,
    )
)
async def _allow_off(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await _toggle(ctx, "allow_other", "代查", False)


@commands.command(
    Entry(
        id="settings.source",
        title="换源",
        aliases=(r"(?:[切更]?换|设置)(?:(?:数据)?源|查分器)",),
        params=(
            Param(
                "source",
                r"\s*(?:落雪|水鱼)",
                error="要写清楚换成「落雪」还是「水鱼」才行mai~",
            ),
        ),
        bypass_prefix=True,
    )
)
async def _source(ctx, params) -> None:  # type: ignore[no-untyped-def]
    source = "lxns" if params["source"].strip() == "落雪" else "diving-fish"
    await _set_source(ctx, source)


@commands.command(
    Entry(
        id="settings.lx_token",
        title="绑定落雪令牌",
        aliases=(r"(?:绑定|bind)\s*落雪",),
        params=(
            Param(
                "token",
                r"\s*[A-Za-z0-9_=-]{44}",
                error="后面要接上44位的落雪个人令牌才行mai~",
            ),
        ),
        bypass_prefix=True,
    )
)
async def _token(ctx, params) -> None:  # type: ignore[no-untyped-def]
    async with session_scope() as db:
        binding = await repo.get_binding(db, ctx.user_id)
        status = binding.status
        ref = binding.subject_ref
    if status != "bound" or not ref:
        await ctx.send.text("要先用「绑定」完成 Lemonkuma 绑定，再发落雪令牌mai~")
        return
    token = params["token"].strip()
    try:
        result = await lemon_client.import_lxns(ref, str(ctx.user_id), token)
    except ConsentRequired:
        await ctx.send.text("绑定授权过期了呢，重新绑定后再试吧~")
        return
    except LemonError as exc:
        if exc.code == "INVALID_ARGUMENT":
            await ctx.send.text("这个落雪令牌无效，检查一下再发吧mai~")
        elif exc.code == "NOT_FOUND":
            await ctx.send.text("Lemonkuma 没找到这个绑定，先重新绑定一次吧~")
        elif exc.code == "FORBIDDEN":
            await ctx.send.text("这次绑定缺少导入权限，重新绑定一次就好mai~")
        else:
            await ctx.send.text("导入失败了，稍后再试试吧~")
        return
    async with session_scope() as db:
        config = await repo.get_config(db, ctx.user_id)
        config.lx_personal_token = token
    if result.get("imported"):
        await ctx.send.text("落雪令牌导入好啦，数据已经接上了mai~")
    elif result.get("state") == "Active":
        await ctx.send.text("你已经有一条有效的 OAuth 链接，落雪令牌不用覆盖啦~")
    else:
        reason = result.get("reason") or "未知原因"
        await ctx.send.text(f"现有链接没有覆盖（{reason}），建议重新绑定一次后再试~")


def _page(page_id: str, parent: str, scene: Scene) -> MenuPage:
    return MenuPage(
        id=page_id,
        title="设置",
        parent=parent,
        scenes=frozenset({scene}),
        buttons=(
            Button(
                kind=ButtonKind.ENTER,
                action="enter",
                label="姓名框",
                enter_text="姓名框",
            ),
            Button(
                kind=ButtonKind.ENTER,
                action="enter",
                label="背景",
                enter_text="背景",
            ),
            Button(
                kind=ButtonKind.ENTER,
                action="enter",
                label="头像",
                enter_text="头像",
            ),
            Button(action="toggle_rating_tj", label="定数分析开关"),
            Button(action="toggle_allow_other", label="代查开关"),
            Button(action="source", label="换源：落雪", args={"source": "lxns"}),
            Button(
                action="source",
                label="换源：水鱼",
                args={"source": "diving-fish"},
            ),
            Button(
                kind=ButtonKind.ENTER,
                action="enter",
                label="绑定落雪令牌",
                enter_text="绑定落雪 ",
            ),
            Button(
                kind=ButtonKind.ENTER,
                action="enter",
                label="绑定",
                enter_text="绑定",
            ),
            Button(
                kind=ButtonKind.ENTER,
                action="enter",
                label="解绑",
                enter_text="解绑",
            ),
            menus.nav_button("返回", parent),
        ),
    )


registry.page(_page("page.settings", "root.group", Scene.GROUP))
registry.page(_page("page.settings.c2c", "root.c2c", Scene.C2C))


@actions.action("page.settings", "toggle_rating_tj")
async def _rating_toggle(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    async with session_scope() as db:
        config = await repo.get_config(db, ctx.user_id)
        config.rating_tj = not config.rating_tj
        value = config.rating_tj
    await _toggle(ctx, "rating_tj", "定数分析", value)


@actions.action("page.settings", "toggle_allow_other")
async def _allow_toggle(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    async with session_scope() as db:
        config = await repo.get_config(db, ctx.user_id)
        config.allow_other = not config.allow_other
        value = config.allow_other
    await _toggle(ctx, "allow_other", "代查", value)


@actions.action("page.settings", "source")
async def _source_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _set_source(ctx, str(payload.args.get("source") or "lxns"))
