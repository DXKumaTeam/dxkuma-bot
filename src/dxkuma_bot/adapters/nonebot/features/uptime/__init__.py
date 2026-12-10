from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dxkuma_bot.adapters.http.renderer import render_client
from dxkuma_bot.adapters.nonebot.send import escape_markdown, inline_image
from dxkuma_bot.application import commands
from dxkuma_bot.application.registry import Entry
from dxkuma_bot.config import settings

from .util import format_status, get_latency_series, get_status, get_status_history

STICKER = Path("resources/reactions/awkward.png")
SOURCE_ERROR = "（数据源出了点问题）"
DISCLAIMER = "数据仅供参考，不代表实时网络情况"


@commands.command(
    Entry(
        id="uptime.maiup",
        title="舞萌在线",
        aliases=(r"(?i:(?:舞萌|mai)(?:在线|up))",),
        bypass_prefix=True,
        panel=True,
        panel_text="舞萌在线",
    )
)
async def _maiup(ctx, params) -> None:  # type: ignore[no-untyped-def]
    status, history = await asyncio.gather(
        get_status(), get_status_history(), return_exceptions=True
    )
    if isinstance(status, BaseException):
        if await asyncio.to_thread(STICKER.is_file):
            await ctx.send.send(text=SOURCE_ERROR, image=STICKER)
        else:
            await ctx.send.text(SOURCE_ERROR)
        return

    status_text = format_status(status)
    series = (
        get_latency_series(history) if isinstance(history, dict) else {}
    )
    if not series:
        await ctx.send.text(status_text)
        return

    data = _chart_data(series)
    try:
        rendered = await render_client.render(
            "uptime-chart", data, scene=ctx.scene
        )
        image = await inline_image(rendered.content, "延迟曲线")
    except Exception:
        await ctx.send.text(status_text)
        return

    await ctx.send.send(
        markdown=(
            escape_markdown(status_text)
            + "\r\n\r\n"
            + image
            + "\r\n\r\n"
            + DISCLAIMER
        )
    )


def _chart_data(series: dict[str, list[tuple[int, float]]]) -> dict:
    tz = ZoneInfo(settings.timezone)
    result = []
    for name, points in series.items():
        result.append(
            {
                "name": name,
                "points": [
                    {
                        "timestamp": bucket * 15 * 60,
                        "time": datetime.fromtimestamp(
                            bucket * 15 * 60, tz=UTC
                        )
                        .astimezone(tz)
                        .strftime("%H:%M"),
                        "latency": latency,
                    }
                    for bucket, latency in points
                ],
            }
        )
    return {
        "series": result,
        "xLabel": f"时间（{settings.timezone}）",
        "yLabel": "延迟（毫秒）",
        "footer": "迪拉熊Bot绘制",
    }
