from __future__ import annotations

import contextlib
import random

from nonebot import on_message
from nonebot.adapters.qq import Bot, Event
from nonebot.exception import NoneBotException

from dxkuma_bot.infra.hashing import get_hash_hexdigest

SHORTEST_TIMES = 3

last_message: dict[str, str] = {}
message_times: dict[str, list[str]] = {}


def message_preprocess(event: Event) -> str:
    parts: list[str] = []
    for segment in event.get_message():
        if segment.type == "text":
            parts.append(str(segment.data.get("text", "")))
        elif segment.type in {"image", "file_image"}:
            parts.append(str(segment.data.get("url", "")))
        else:
            parts.append(str(segment))
    return "".join(parts)


async def _repeater(event: Event) -> bool:
    group = getattr(event, "group_openid", None)
    if not group:
        return False
    message = message_preprocess(event)
    if not message:
        return False
    digest = get_hash_hexdigest(message)
    if last_message.get(group, "") != digest:
        last_message[group] = digest
        message_times[group] = []
    user = event.get_user_id()
    if user in message_times[group]:
        return False
    message_times[group].append(user)
    if len(message_times[group]) != SHORTEST_TIMES:
        return False
    return random.random() < 0.9


_repeater_matcher = on_message(rule=_repeater, priority=2**10, block=False)


@_repeater_matcher.handle()
async def _repeat(bot: Bot, event: Event) -> None:
    with contextlib.suppress(NoneBotException):
        await bot.send(event, event.get_message())
