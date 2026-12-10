"""机厅状态文案与面板数据。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dxkuma_bot.adapters.nonebot.ctx import Ctx
from dxkuma_bot.adapters.nonebot.send import (
    action_button,
    enter_button,
    escape_markdown,
    inline_image,
)
from dxkuma_bot.adapters.http.renderer import render_client
from dxkuma_bot.application.payload import Payload
from dxkuma_bot.config import settings

STICKER_DIR = Path("resources/reactions")


async def send_sticker(ctx: Ctx, text: str, name: str) -> None:
    path = STICKER_DIR / name
    if path.is_file():
        await ctx.send.send(text=text, image=path)
    else:
        await ctx.send.text(text)


def _format_time(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    local = value.astimezone(ZoneInfo(settings.timezone))
    offset = local.strftime("%z")
    return (
        f"{local.year % 100:02d}年{local.month}月{local.day}日 "
        f"{local.hour:02d}:{local.minute:02d}{offset}"
    )


def _num2action(now: int, before: int) -> tuple[str, int]:
    if now > before:
        return "增加", now - before
    if now < before:
        return "减少", before - now
    return "减少", 0


def arcade_text(arcade: dict) -> str:
    if not arcade.get("last_action"):
        return "从来没有更新过"

    lines: list[str] = []
    count = arcade.get("count", 0)
    lines.append(f"当前有{count}卡在排" if count > 0 else "还没有人排卡")
    lines.append("")
    last = arcade["last_action"]
    lines.append(f"最后在{_format_time(last['time'])}")
    action, delta = _num2action(count, last.get("before", 0))
    group = last.get("group")
    operator = last.get("operator")
    if not group and not operator:
        operator_name = "迪拉熊"
    else:
        operator_name = f"{group or '未知群'}::{operator or '神秘人'}"
    lines.append(f"由{operator_name}{action}{delta}卡")
    lines.append("")
    times = arcade.get("action_times", 0)
    if times > 0:
        lines.append(f"为今日（UTC+4）第{times}次更新")
    else:
        lines.append("今日（UTC+4）还没有被更新过")
    return "\r\n".join(lines)


def panel_data(arcades: list[dict]) -> dict:
    return {
        "arcades": [
            {
                "name": arcade["name"],
                "count": arcade["count"],
                "actionTimes": arcade["action_times"],
                "aliases": arcade["aliases"],
                "lines": arcade_text(arcade).split("\r\n"),
            }
            for arcade in arcades
        ],
        "timezone": "UTC+4",
    }


def panel_text(arcades: list[dict]) -> str:
    blocks = [f"{arcade['name']}\r\n{arcade_text(arcade)}" for arcade in arcades]
    return "\r\n\r\n".join(blocks)


def count_rows(ctx: Ctx, arcade_id: str | None = None) -> list[list]:
    args = {"arcade_id": arcade_id} if arcade_id else {}
    add = action_button(
        "计数+1",
        Payload.create(
            scene=ctx.scene,
            menu="page.queue",
            action="count.add",
            args=args,
            uid=ctx.user_id,
        ),
        uid=ctx.openid,
    )
    sub = action_button(
        "计数-1",
        Payload.create(
            scene=ctx.scene,
            menu="page.queue",
            action="count.sub",
            args=args,
            uid=ctx.user_id,
        ),
        uid=ctx.openid,
    )
    return [[add, sub]]


def command_rows() -> list[list]:
    return [
        [
            enter_button("绑定机厅", "绑定机厅 "),
            enter_button("注册机厅", "注册机厅 "),
            enter_button("搜索机厅", "搜索机厅 "),
        ],
        [
            enter_button("添加别名", "添加别名 "),
            enter_button("删除别名", "删除别名 "),
        ],
    ]


async def send_panel(ctx: Ctx, arcades: list[dict]) -> None:
    rows = count_rows(ctx)
    try:
        rendered = await render_client.render(
            "queue-panel", panel_data(arcades), scene=ctx.scene
        )
        image = await inline_image(rendered.content, "机厅状态")
        await ctx.send.send(
            markdown=image + "\r\n\r\n" + escape_markdown(panel_text(arcades)),
            keyboard_rows=rows,
        )
    except Exception:
        await ctx.send.send(
            markdown=escape_markdown(panel_text(arcades)), keyboard_rows=rows
        )
