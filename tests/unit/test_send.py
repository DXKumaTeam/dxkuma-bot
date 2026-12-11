from __future__ import annotations

import io

import nonebot
import pytest
from nonebot.adapters.qq import Adapter, Bot
from nonebot.adapters.qq.bot import Bot as QQBot
from nonebot.adapters.qq.config import BotInfo
from nonebot.adapters.qq.event import Event, EventType
from nonebot.adapters.qq.message import Message
from nonebot.adapters.qq.models import MessageCardContent
from PIL import Image as PILImage

from dxkuma_bot.adapters.nonebot import send as send_mod
from dxkuma_bot.adapters.nonebot.media import sniff_image_type
from dxkuma_bot.adapters.nonebot.send import (
    SendContext,
    action_button,
    enter_button,
    keyboard,
    link_button,
)
from dxkuma_bot.application.payload import Payload


class FakeEvent(Event):
    __type__ = EventType.GROUP_MESSAGE_CREATE

    def get_type(self) -> str:
        return "message"

    def get_user_id(self) -> str:
        return "u1"

    def get_session_id(self) -> str:
        return "s"

    def get_message(self) -> Message:
        return Message("x")

    def get_plaintext(self) -> str:
        return "x"


@pytest.fixture(autouse=True)
def clear_caches() -> None:
    send_mod._state_cache.clear()


def make_bot() -> Bot:
    return Bot(Adapter(nonebot.get_driver()), "1", BotInfo(id="1", secret="secret"))


def make_ctx(scene: str = "group") -> SendContext:
    return SendContext(
        bot=make_bot(),
        event=FakeEvent(),
        openid="u1",
        group_openid="g1" if scene == "group" else None,
        scene=scene,
    )


def payload(action: str = "test") -> Payload:
    return Payload.create(scene="group", menu="page.test", action=action, uid=1)


def png_bytes() -> bytes:
    out = io.BytesIO()
    PILImage.new("RGB", (2, 2), "red").save(out, format="PNG")
    return out.getvalue()


def test_sniff_image_type() -> None:
    assert sniff_image_type(png_bytes()) == "image/png"
    assert sniff_image_type(b"\xff\xd8\xffrest") == "image/jpeg"
    assert sniff_image_type(b"GIF89a..") == "image/gif"
    assert sniff_image_type(b"RIFF0000WEBP") == "image/webp"
    assert sniff_image_type(b"not an image") is None


def test_action_button_carries_payload_and_modal() -> None:
    button = action_button(
        "解绑",
        payload(),
        uid="u1",
        style=3,
        mutex="choice",
        visited_label="已选",
        modal="确定吗？",
    )
    assert button.action is not None
    assert button.action.data == button.id
    assert button.action.modal is not None
    assert button.action.modal.content == "确定吗？"
    assert button.action.permission is not None
    assert button.action.permission.specify_user_ids == ["u1"]
    assert button.group_id == "choice"
    assert button.render_data is not None
    assert button.render_data.visited_label == "已选"
    assert button.render_data.style == 3


def test_modal_and_labels_are_truncated() -> None:
    button = action_button("一" * 20, payload(), modal="确" * 60)
    assert button.render_data is not None
    assert len(button.render_data.label or "") == 10
    assert button.action is not None
    assert button.action.modal is not None
    assert len(button.action.modal.content or "") == 40


def test_keyboard_caps_rows_and_width() -> None:
    rows = [[action_button(str(i), payload()) for i in range(7)] for _ in range(6)]
    kb = keyboard(rows)
    assert kb.content is not None
    assert len(kb.content.rows or []) == 5
    assert all(len(row.buttons or []) == 5 for row in kb.content.rows or [])


def test_enter_and_link_buttons() -> None:
    enter = enter_button("开始", "开始猜歌")
    assert enter.action is not None
    assert enter.action.type == 2
    assert enter.action.enter is True
    link = link_button("去看", "https://example.com")
    assert link.action is not None
    assert link.action.type == 0
    assert link.action.data == "https://example.com"


async def test_send_uses_markdown_inline_image_and_passes_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = make_ctx()
    captured: list[Message] = []

    async def fake_send(event: Event, message: Message, **kwargs: object):  # type: ignore[no-untyped-def]
        captured.append(message)
        return type("R", (), {"id": "m1"})()

    monkeypatch.setattr(ctx.bot, "send", fake_send)

    async def fake_media(content: bytes, *, bot: QQBot | None = None) -> str:
        return "qqbot-media://image/v1/token"

    monkeypatch.setattr(send_mod, "media_url", fake_media)

    message_id = await ctx.send(
        markdown="标题",
        image=png_bytes(),
        keyboard_rows=[[enter_button("再来", "再来")]],
    )

    assert message_id == "m1"
    message = captured[0]
    assert [seg.type for seg in message] == ["mention_user", "markdown", "keyboard"]
    assert (
        "qqbot-media://image/v1/token"
        in message["markdown"][0].data["markdown"].content
    )
    QQBot._resolve_message_conflicts(message, is_group=True)


async def test_send_falls_back_to_media_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = make_ctx()
    captured: list[Message] = []

    async def fake_send(event: Event, message: Message, **kwargs: object):  # type: ignore[no-untyped-def]
        captured.append(message)
        return type("R", (), {"id": "m1"})()

    async def none(*args: object, **kwargs: object) -> None:
        return None

    monkeypatch.setattr(ctx.bot, "send", fake_send)
    monkeypatch.setattr(send_mod, "media_url", none)

    await ctx.send(text="标题", image=png_bytes())

    assert [seg.type for seg in captured[0]] == ["file_image"]
    assert [seg.type for seg in captured[1]] == ["mention_user", "markdown"]
    assert "qqbot-media://" not in captured[1]["markdown"][0].data["markdown"].content


async def test_card_can_carry_keyboard(monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = make_ctx()
    captured: list[Message] = []

    async def fake_send(event: Event, message: Message, **kwargs: object):  # type: ignore[no-untyped-def]
        captured.append(message)

    monkeypatch.setattr(ctx.bot, "send", fake_send)
    card = MessageCardContent(
        title="标题",
        description="描述",
        url="https://example.com/v",
        pic_url="https://example.com/p.png",
    )
    await ctx.send(
        card=card, keyboard_rows=[[link_button("去看", "https://example.com")]]
    )
    assert [seg.type for seg in captured[0]] == ["card", "keyboard"]
    QQBot._resolve_message_conflicts(captured[0], is_group=True)


async def test_c2c_quota_switches_to_active(monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = make_ctx("c2c")
    passive: list[Message] = []
    active: list[Message] = []

    async def fake_send(event: Event, message: Message, **kwargs: object):  # type: ignore[no-untyped-def]
        passive.append(message)

    async def fake_active(openid: str, message: Message, **kwargs: object):  # type: ignore[no-untyped-def]
        active.append(message)

    monkeypatch.setattr(ctx.bot, "send", fake_send)
    monkeypatch.setattr(ctx.bot, "send_to_c2c", fake_active)

    for _ in range(5):
        await ctx.send(text="hi", at_sender=False)

    assert len(passive) == 4
    assert len(active) == 1
    assert ctx.limit == 4


async def test_group_admin_gets_fifty_replies(monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = make_ctx()
    sent: list[Message] = []

    async def fake_send(event: Event, message: Message, **kwargs: object):  # type: ignore[no-untyped-def]
        sent.append(message)

    async def fake_state(group_id: str):  # type: ignore[no-untyped-def]
        return type("S", (), {"member_role": "admin", "allow_proactive_msg": True})()

    monkeypatch.setattr(ctx.bot, "send", fake_send)
    monkeypatch.setattr(ctx.bot, "get_group_bot_state", fake_state)

    for _ in range(6):
        await ctx.send(text="hi", at_sender=False)

    assert len(sent) == 6
    assert ctx.limit == 50


async def test_group_member_without_active_drops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = make_ctx()
    sent: list[Message] = []

    async def fake_send(event: Event, message: Message, **kwargs: object):  # type: ignore[no-untyped-def]
        sent.append(message)
        return type("R", (), {"id": "m"})()

    async def fake_state(group_id: str):  # type: ignore[no-untyped-def]
        return type("S", (), {"member_role": "member", "allow_proactive_msg": False})()

    monkeypatch.setattr(ctx.bot, "send", fake_send)
    monkeypatch.setattr(ctx.bot, "get_group_bot_state", fake_state)

    for _ in range(5):
        assert await ctx.send(text="hi", at_sender=False) is not None
    assert await ctx.send(text="too much", at_sender=False) is None
    assert len(sent) == 5


async def test_unreplyable_event_falls_back_to_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = make_ctx()
    active: list[Message] = []

    async def fake_send(event: Event, message: Message, **kwargs: object):  # type: ignore[no-untyped-def]
        raise RuntimeError("Event cannot be replied to!")

    async def fake_active(group_openid: str, message: Message, **kwargs: object):  # type: ignore[no-untyped-def]
        active.append(message)
        return type("R", (), {"id": "m1"})()

    monkeypatch.setattr(ctx.bot, "send", fake_send)
    monkeypatch.setattr(ctx.bot, "send_to_group", fake_active)

    assert await ctx.send(text="bye", at_sender=False) == "m1"
    assert len(active) == 1


async def test_typing_only_in_c2c(monkeypatch: pytest.MonkeyPatch) -> None:
    group = make_ctx()
    c2c = make_ctx("c2c")
    group_sent: list[Message] = []
    c2c_sent: list[Message] = []

    async def group_send(event: Event, message: Message, **kwargs: object):  # type: ignore[no-untyped-def]
        group_sent.append(message)

    async def c2c_send(event: Event, message: Message, **kwargs: object):  # type: ignore[no-untyped-def]
        c2c_sent.append(message)

    monkeypatch.setattr(group.bot, "send", group_send)
    monkeypatch.setattr(c2c.bot, "send", c2c_send)

    await group.notify_typing()
    await c2c.notify_typing()

    assert group_sent == []
    assert [seg.type for seg in c2c_sent[0]] == ["input_notify"]
