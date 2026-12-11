from __future__ import annotations

from dataclasses import dataclass

from nonebot.adapters.qq import Bot
from nonebot.adapters.qq.event import Event

from dxkuma_bot.adapters.nonebot.send import SendContext


@dataclass
class Ctx:
    bot: Bot
    event: Event
    scene: str
    openid: str
    group_openid: str | None
    user_id: int
    group_id: int | None
    send: SendContext
    is_admin: bool = False
    display_name: str | None = None
    avatar_url: str | None = None

    @property
    def is_group(self) -> bool:
        return self.scene == "group"


def scene_of(event: Event) -> str:
    name = type(event).__name__
    if "Group" in name:
        return "group"
    return "c2c"
