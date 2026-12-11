from __future__ import annotations

import asyncio
import io
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nonebot.adapters.qq import Bot
from nonebot.adapters.qq import MessageSegment as QQSegment
from nonebot.adapters.qq.event import Event
from nonebot.adapters.qq.message import Message as QQMessage
from nonebot.adapters.qq.models import (
    Action,
    InlineKeyboard,
    InlineKeyboardRow,
    InputNotify,
    MessageCard,
    MessageCardContent,
    MessageKeyboard,
    MessageMarkdown,
    Modal,
    Permission,
    RenderData,
)
from nonebot.adapters.qq.models import (
    Button as QQButton,
)
from PIL import Image as PILImage

from dxkuma_bot.adapters.http.renderer import (
    ANIMATED_TEMPLATES,
    HEAVY_TEMPLATES,
    render_client,
)
from dxkuma_bot.adapters.nonebot.media import media_url
from dxkuma_bot.adapters.storage import MediaUnavailable, static_image_url
from dxkuma_bot.application.payload import Payload

MAX_SIDE = 500
PASSIVE_WINDOW = 3600
C2C_REPLY_LIMIT = 4
GROUP_REPLY_LIMIT = 5
GROUP_ADMIN_REPLY_LIMIT = 50
STATE_TTL = 600
UNSUPPORT_TIPS = "该版本暂不支持查看此消息，请升级至最新版 QQ。"

logger = logging.getLogger("dxkuma_bot.send")

_state_cache: dict[str, tuple[float, str, bool]] = {}


def escape_markdown(text: str) -> str:
    for ch in ("\\", "*", "_", "[", "]", "(", ")", "~", "`", "!"):
        text = text.replace(ch, f"\\{ch}")
    return text


def scaled_size(width: int, height: int, max_side: int = MAX_SIDE) -> tuple[int, int]:
    if max(width, height) <= max_side:
        return width, height
    ratio = max_side / max(width, height)
    return max(1, round(width * ratio)), max(1, round(height * ratio))


def image_line(alt: str, url: str, width: int, height: int) -> str:
    return f"![{escape_markdown(alt)} #{width}px #{height}px]({url})"


async def inline_image(
    content: bytes, alt: str = "图", *, bot: Bot | None = None
) -> str:
    """把图片转存为平台素材并写成 Markdown 行；不可用抛 MediaUnavailable。"""
    with PILImage.open(io.BytesIO(content)) as im:
        width, height = scaled_size(*im.size)
    url = await media_url(content, bot=bot)
    if url is None:
        raise MediaUnavailable
    return image_line(alt, url, width, height)


@dataclass
class Panel:
    markdown: str
    rows: list[list[QQButton]] = field(default_factory=list)


def action_button(
    label: str,
    payload: Payload,
    *,
    admin: bool = False,
    uid: str | None = None,
    style: int = 1,
    mutex: str | None = None,
    visited_label: str | None = None,
    modal: str | None = None,
) -> QQButton:
    token = payload.encode(_key())
    button_id = f"menu:{token}"
    permission = (
        Permission(type=0, specify_user_ids=[uid]) if uid else Permission(type=2)
    )
    action = Action(
        type=1,
        data=button_id,
        permission=permission,
        unsupport_tips=UNSUPPORT_TIPS,
    )
    if modal:
        action.modal = Modal(
            content=modal[:40], confirm_text="确认", cancel_text="取消"
        )
    return QQButton(
        id=button_id,
        group_id=mutex,
        render_data=RenderData(
            label=label[:10],
            visited_label=(visited_label or label)[:10],
            style=style,
        ),
        action=action,
    )


def enter_button(label: str, command: str, *, style: int = 0) -> QQButton:
    return QQButton(
        id=command,
        render_data=RenderData(label=label[:10], visited_label=label[:10], style=style),
        action=Action(
            type=2,
            data=command,
            enter=True,
            permission=Permission(type=2),
            unsupport_tips=UNSUPPORT_TIPS,
        ),
    )


def link_button(label: str, url: str) -> QQButton:
    return QQButton(
        id=url,
        render_data=RenderData(label=label[:10], visited_label=label[:10], style=4),
        action=Action(
            type=0,
            data=url,
            permission=Permission(type=2),
            unsupport_tips=UNSUPPORT_TIPS,
        ),
    )


def keyboard(rows: list[list[QQButton]]) -> MessageKeyboard:
    content = InlineKeyboard(
        rows=[InlineKeyboardRow(buttons=row[:5]) for row in rows[:5] if row]
    )
    return MessageKeyboard(content=content)


def _key() -> str:
    from dxkuma_bot.config import settings

    return settings.payload_hmac_key


@dataclass
class SendContext:
    bot: Bot
    event: Event
    openid: str
    group_openid: str | None
    scene: str
    reply_id: str | None = None
    sent: int = 0
    started: float = field(default_factory=time.monotonic)
    limit: int = GROUP_REPLY_LIMIT

    def __post_init__(self) -> None:
        if self.scene == "c2c":
            self.limit = C2C_REPLY_LIMIT

    def _roll_window(self) -> None:
        if time.monotonic() - self.started >= PASSIVE_WINDOW:
            self.sent = 0
            self.started = time.monotonic()
            self.limit = C2C_REPLY_LIMIT if self.scene == "c2c" else GROUP_REPLY_LIMIT

    async def _group_state(self) -> tuple[str, bool] | None:
        if not self.group_openid:
            return None
        cached = _state_cache.get(self.group_openid)
        if cached and cached[0] > time.monotonic():
            return cached[1], cached[2]
        try:
            state = await self.bot.get_group_bot_state(group_id=self.group_openid)
        except Exception:
            logger.warning("查询群机器人状态失败", exc_info=True)
            return None
        _state_cache[self.group_openid] = (
            time.monotonic() + STATE_TTL,
            state.member_role,
            state.allow_proactive_msg,
        )
        return state.member_role, state.allow_proactive_msg

    async def _quota_mode(self) -> str:
        self._roll_window()
        if self.sent < self.limit:
            return "passive"
        if self.scene == "c2c":
            return "active"
        state = await self._group_state()
        if state is None:
            return "active"
        role, allow_active = state
        if role in ("owner", "admin"):
            self.limit = GROUP_ADMIN_REPLY_LIMIT
            if self.sent < self.limit:
                return "passive"
        return "active" if allow_active else "drop"

    def _response_id(self, response: Any) -> str | None:
        value = getattr(response, "id", None)
        return str(value) if value else None

    async def _send_active(self, message: QQMessage) -> Any:
        try:
            if self.scene == "group" and self.group_openid:
                return await self.bot.send_to_group(
                    group_openid=self.group_openid, message=message
                )
            return await self.bot.send_to_c2c(openid=self.openid, message=message)
        except Exception:
            logger.warning("主动消息发送失败", exc_info=True)
            return None

    async def _dispatch(self, message: QQMessage) -> Any:
        mode = await self._quota_mode()
        if mode == "drop":
            logger.info("被动回复额度耗尽，消息已丢弃 scene=%s", self.scene)
            return None
        self.sent += 1
        if mode == "active":
            return await self._send_active(message)
        try:
            return await self.bot.send(event=self.event, message=message)
        except RuntimeError:
            # 少数通知事件（如 GROUP_MEMBER_REMOVE）没有可用的 msg_id/event_id
            return await self._send_active(message)

    async def send(
        self,
        *,
        markdown: str | None = None,
        text: str | None = None,
        image: bytes | Path | None = None,
        keyboard_rows: list[list[QQButton]] | None = None,
        at_sender: bool = True,
        card: MessageCardContent | None = None,
    ) -> str | None:
        if card is not None:
            return await self._send_card(card, keyboard_rows)
        body = markdown if markdown is not None else escape_markdown(text or "")
        inline_used = False
        extra: QQMessage | None = None
        if image is not None:
            content = (
                await asyncio.to_thread(image.read_bytes)
                if isinstance(image, Path)
                else image
            )
            try:
                line = await inline_image(content, bot=self.bot)
                body = f"{body}\r\n{line}" if body else line
                inline_used = True
            except MediaUnavailable:
                extra = QQMessage(
                    [QQSegment.file_image(content, file_name="image.png")]
                )
        if extra is not None:
            try:
                await self._dispatch(extra)
            except Exception:
                logger.warning("图片消息发送失败", exc_info=True)
        segments: list = []
        if at_sender and self.openid:
            segments.append(QQSegment.mention_user(self.openid))
        if keyboard_rows and not body:
            body = " "
        if body:
            segments.append(
                QQSegment.markdown(
                    MessageMarkdown(
                        content=body, force_verify_image_resource=inline_used
                    )
                )
            )
        if keyboard_rows:
            segments.append(QQSegment.keyboard(keyboard(keyboard_rows)))
        if not segments:
            segments.append(QQSegment.markdown(MessageMarkdown(content=" ")))
        return self._response_id(await self._dispatch(QQMessage(segments)))

    async def _send_card(
        self, card: MessageCardContent, rows: list[list[QQButton]] | None = None
    ) -> str | None:
        segments: list = [QQSegment.card(MessageCard(type="tuwen", content=card))]
        if rows:
            segments.append(QQSegment.keyboard(keyboard(rows)))
        try:
            return self._response_id(await self._dispatch(QQMessage(segments)))
        except Exception:
            logger.warning("卡片发送失败", exc_info=True)
            return None

    async def notify_typing(self, seconds: int = 30) -> None:
        if self.scene != "c2c":
            return
        message = QQMessage(
            [QQSegment.input_notify(InputNotify(input_second=min(60, max(1, seconds))))]
        )
        try:
            await self._dispatch(message)
        except Exception:
            logger.warning("输入中状态发送失败", exc_info=True)

    async def recall(self, message_id: str | None) -> None:
        if not message_id:
            return
        try:
            if self.scene == "group" and self.group_openid:
                await self.bot.delete_group_message(
                    group_openid=self.group_openid, message_id=message_id
                )
            else:
                await self.bot.delete_c2c_message(
                    openid=self.openid, message_id=message_id
                )
        except Exception:
            pass

    async def text(self, text: str, *, at_sender: bool = True) -> None:
        await self.send(text=text, at_sender=at_sender)

    async def send_image(self, content: bytes, *, at_sender: bool = True) -> None:
        await self.send(image=content, at_sender=at_sender)

    async def send_rendered(
        self,
        template: str,
        data: dict,
        *,
        alt: str = "结果",
        at_sender: bool = True,
    ) -> None:
        if self.scene == "c2c" and template in ANIMATED_TEMPLATES:
            await self.notify_typing(30)
        elif self.scene == "c2c" and template in HEAVY_TEMPLATES:
            await self.notify_typing(15)
        try:
            rendered = await render_client.render(template, data, scene=self.scene)
        except Exception:
            await self.send(
                markdown=escape_markdown("渲染失败啦，稍后再试试吧~"),
                at_sender=at_sender,
            )
            return
        try:
            body = await inline_image(rendered.content, alt, bot=self.bot)
        except MediaUnavailable:
            await self._dispatch(
                QQMessage(
                    [QQSegment.file_image(rendered.content, file_name="render.png")]
                )
            )
            return
        await self.send(markdown=body, at_sender=at_sender)


async def upload_sticker(path: Path) -> str:
    return await static_image_url(path)
