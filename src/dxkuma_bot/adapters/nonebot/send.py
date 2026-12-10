from __future__ import annotations

import io
import time
from dataclasses import dataclass, field
from pathlib import Path

from nonebot.adapters.qq import Bot
from nonebot.adapters.qq import MessageSegment as QQSegment
from nonebot.adapters.qq.message import Message as QQMessage
from nonebot.adapters.qq.models import MessageCard, MessageCardContent
from nonebot_plugin_alconna import (
    At,
    Button,
    Image,
    Keyboard,
    Text,
    UniMessage,
)
from nonebot_plugin_alconna.builtins.uniseg.markdown import Markdown
from PIL import Image as PILImage

from dxkuma_bot.adapters.http.renderer import render_client
from dxkuma_bot.adapters.storage import upload_bytes, upload_static_image
from dxkuma_bot.application.payload import Payload

MAX_SIDE = 500
PASSIVE_LIMIT = 5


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


async def inline_image(content: bytes, alt: str = "图") -> str:
    with PILImage.open(io.BytesIO(content)) as im:
        width, height = scaled_size(*im.size)
    url = await upload_bytes(content, "render")
    return image_line(alt, url, width, height)


@dataclass
class Panel:
    markdown: str
    rows: list[list[Button]] = field(default_factory=list)


def action_button(
    label: str, payload: Payload, *, admin: bool = False, uid: str | None = None
) -> Button:
    token = payload.encode(_key())
    permission = [At("user", uid)] if uid else []
    return Button("action", id=f"menu:{token}", label=label, permission=permission)


def enter_button(label: str, command: str) -> Button:
    return Button("enter", label=label, text=command)


def link_button(label: str, url: str) -> Button:
    return Button("link", label=label, url=url)


def _key() -> str:
    from dxkuma_bot.config import settings

    return settings.payload_hmac_key


def keyboard(rows: list[list[Button]]) -> Keyboard:
    return Keyboard(buttons=rows)  # ty: ignore[invalid-argument-type]


@dataclass
class SendContext:
    bot: Bot
    openid: str
    group_openid: str | None
    scene: str
    reply_id: str | None = None
    sent: int = 0
    started: float = field(default_factory=time.monotonic)

    def _budget_ok(self) -> bool:
        if time.monotonic() - self.started > 300:
            self.sent = 0
            self.started = time.monotonic()
        return self.sent < PASSIVE_LIMIT

    async def send(
        self,
        *,
        markdown: str | None = None,
        text: str | None = None,
        image: bytes | Path | None = None,
        keyboard_rows: list[list[Button]] | None = None,
        at_sender: bool = True,
        card: MessageCardContent | None = None,
    ) -> str | None:
        if card is not None:
            return await self._send_card(card)
        segments: list = []
        if at_sender and self.openid:
            segments.append(At("user", self.openid))
        if image is not None:
            if isinstance(image, Path):
                segments.append(Image(path=str(image)))
            else:
                segments.append(Image(raw=image))
        body = markdown if markdown is not None else escape_markdown(text or "")
        if body:
            segments.append(Markdown(content=body))
        if keyboard_rows:
            segments.append(keyboard(keyboard_rows))
        message = UniMessage(segments)
        self.sent += 1
        receipt = await message.send(at_sender=False)
        try:
            return str(receipt.msg_ids[0]["message_id"])
        except Exception:
            return None

    async def _send_card(self, card: MessageCardContent) -> str | None:
        segment = QQSegment.card(MessageCard(type="tuwen", content=card))
        message = QQMessage(segment)
        try:
            if self.scene == "group" and self.group_openid:
                response = await self.bot.send_to_group(
                    group_openid=self.group_openid, message=message
                )
            else:
                response = await self.bot.send_to_c2c(
                    openid=self.openid, message=message
                )
            return getattr(response, "id", None)
        except Exception:
            return None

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
        try:
            rendered = await render_client.render(template, data, scene=self.scene)
            body = await inline_image(rendered.content, alt)
        except Exception:
            await self.send(
                markdown=escape_markdown("渲染失败啦，稍后再试试吧~"),
                at_sender=at_sender,
            )
            return
        await self.send(markdown=body, at_sender=at_sender)


def static_sticker(path: Path, caption: str = "") -> UniMessage:
    segments: list = []
    if caption:
        segments.append(Text(escape_markdown(caption)))
    segments.append(Image(path=str(path)))
    return UniMessage(segments)


async def upload_sticker(path: Path) -> str:
    return await upload_static_image(path)
