from __future__ import annotations

from typing import cast

from nonebot.adapters.qq import Event

from dxkuma_bot.adapters.nonebot.features import (  # noqa: F401
    binding,
    queue,
    wordle,
)
from dxkuma_bot.application.commands import find_intent
from dxkuma_bot.application.registry import Scene


def _intent(text: str, scene: Scene) -> str | None:
    entry = find_intent(text, scene=scene, to_me=True)
    return entry.id if entry else None


def test_binding_legacy_aliases() -> None:
    assert _intent("发起绑定", Scene.C2C) == "binding.bind"
    assert _intent("绑定验证码", Scene.C2C) == "binding.bind"


def test_wordle_page_aliases_do_not_shadow_rank() -> None:
    assert _intent("猜歌", Scene.GROUP) == "wordle.page"
    assert _intent("开字母", Scene.GROUP) == "wordle.page"
    assert _intent("kzm", Scene.GROUP) == "wordle.page"
    assert _intent("猜歌榜", Scene.GROUP) == "wordle.rank"


class _Event:
    def __init__(self, text: str) -> None:
        self._text = text

    def get_plaintext(self) -> str:
        return self._text


async def test_queue_bare_list_aliases() -> None:
    for text in ("ck", "pk", "查卡", "排卡"):
        assert await queue._count_rule(cast(Event, _Event(text)))
    assert not await queue._count_rule(cast(Event, _Event("随便聊聊")))
