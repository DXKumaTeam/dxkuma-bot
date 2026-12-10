"""图库与贴纸的公共工具：路径、编号、限流、榜单与奖励。"""

from __future__ import annotations

import asyncio
import random
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image as PILImage
from sqlalchemy import func, select
from xpinyin import Pinyin
from xxhash import xxh32_hexdigest

from dxkuma_bot.adapters.db.models import (
    GalleryMessage,
    GalleryPoll,
    RankingRecord,
    StarDailyBonus,
)
from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.nonebot.ctx import Ctx
from dxkuma_bot.adapters.nonebot.send import (
    escape_markdown,
    image_line,
    scaled_size,
)
from dxkuma_bot.adapters.storage import upload_static_image
from dxkuma_bot.config import settings

RESOURCES = Path("resources")
GALLERY = RESOURCES / "gallery"
SFW_DIR = GALLERY / "sfw"
NSFW_DIR = GALLERY / "nsfw"
REACTIONS = RESOURCES / "reactions"
POKE_EMOJIS = RESOURCES / "poke_emojis"

LIMIT_MINUTES = 2
LIMIT_TIMES = 6

ROBOT_NAMES = frozenset({"迪拉熊", "dlx"})

_PREFIX = (
    "(?:"
    + "|".join(
        re.escape(prefix)
        for prefix in sorted(settings.command_start_set, key=len, reverse=True)
    )
    + ")?"
)

PICTURE_TEXT = re.compile(
    _PREFIX + r"(?:随机)?(?:迪拉熊|dlx)(?:色图|涩图|st|nsfw)?$",
    re.IGNORECASE,
)
PICTURE_PINYIN = re.compile(
    r"^(?:sui-ji-)?"
    r"(?:di-la-xiong(?:-(?:se-tu|st|nsfw))?|dlx(?:-(?:se-tu|st|nsfw))?)$",
    re.IGNORECASE,
)
VIDEO_TEXT = re.compile(
    _PREFIX + r"(?:随机)?(?:迪拉熊|dlx)(?:视频|sp|v)$", re.IGNORECASE
)
CAO_PINYIN = re.compile(r"^(?:xiang-cao-|xc)(?:di-la-xiong|dlx)$", re.IGNORECASE)

_pinyin = Pinyin()


def item_id(content: bytes) -> str:
    """图库条目编号：图片内容哈希，同一张图共享点赞数。"""
    return xxh32_hexdigest(content)


def pinyin_of(text: str) -> str:
    return _pinyin.get_pinyin(text, "-", None, "lower")


def pinyin_matches(text: str, pattern: re.Pattern[str]) -> bool:
    return pattern.search(pinyin_of(text).strip()) is not None


def _strip_prefixes(text: str, prefixes: set[str]) -> str:
    body = text.strip()
    for prefix in prefixes:
        if body.startswith(prefix):
            return body[len(prefix) :].lstrip()
    return body


def picture_text_ok(text: str) -> bool:
    return PICTURE_TEXT.fullmatch(text.strip()) is not None


def video_text_ok(text: str) -> bool:
    return VIDEO_TEXT.fullmatch(text.strip()) is not None


def hit_rate_limit(
    groups: dict[str, list[datetime]], group_id: str, now: datetime
) -> list[datetime]:
    group = groups.setdefault(group_id, [])
    while group:
        if now - group[0] < timedelta(minutes=LIMIT_MINUTES):
            break
        group.pop(0)
    group.append(now)
    return group


def list_pictures(path: Path) -> list[Path]:
    try:
        return [entry for entry in path.iterdir() if entry.is_file()]
    except OSError:
        return []


def check_image(path: Path) -> bool:
    try:
        with PILImage.open(path) as image:
            image.verify()
    except Exception:
        return False
    return True


async def sticker_markdown(path: Path, caption: str) -> str:
    url = await upload_static_image(path)
    with PILImage.open(path) as image:
        width, height = scaled_size(*image.size)
    line = image_line("表情", url, width, height)
    if not caption:
        return line
    return f"{escape_markdown(caption)}\r\n{line}"


async def send_sticker_file(ctx: Ctx, caption: str, path: Path) -> None:
    if not await asyncio.to_thread(path.is_file):
        await ctx.send.text(caption)
        return
    await ctx.send.send(markdown=await sticker_markdown(path, caption))


async def send_sticker(ctx: Ctx, caption: str, filename: str) -> None:
    await send_sticker_file(ctx, caption, REACTIONS / filename)


async def poll_count(value: str) -> int:
    async with session_scope() as db:
        stmt = select(func.count(func.distinct(GalleryPoll.user_hash))).where(
            GalleryPoll.item_id == value
        )
        return await db.scalar(stmt) or 0


async def record_like(value: str, user_hash: str) -> bool:
    async with session_scope() as db:
        stmt = select(GalleryPoll.id).where(
            GalleryPoll.item_id == value, GalleryPoll.user_hash == user_hash
        )
        if await db.scalar(stmt) is not None:
            return False
        db.add(GalleryPoll(item_id=value, user_hash=user_hash))
        return True


async def register_message(group_id: int, message_id: str, value: str) -> None:
    async with session_scope() as db:
        stmt = select(GalleryMessage).where(
            GalleryMessage.group_id == group_id,
            GalleryMessage.message_id == message_id,
        )
        row = await db.scalar(stmt)
        if row is None:
            db.add(
                GalleryMessage(
                    group_id=group_id, message_id=message_id, item_id=value
                )
            )
        else:
            row.item_id = value


def local_now() -> datetime:
    return datetime.now(ZoneInfo(settings.timezone))


def today() -> date:
    return local_now().date()


def week_key() -> str:
    current = today()
    return f"{current.year}{current.isocalendar()[1]:02d}"


async def update_ranking(owner_id: int, count_type: str) -> None:
    key = week_key()
    column = f"{count_type}_count"
    async with session_scope() as db:
        stmt = select(RankingRecord).where(
            RankingRecord.owner_id == owner_id, RankingRecord.week_key == key
        )
        record = await db.scalar(stmt)
        if record is None:
            record = RankingRecord(
                owner_id=owner_id, week_key=key, created_at=today()
            )
            db.add(record)
        setattr(record, column, getattr(record, column) + 1)


async def reward_text(owner_id: int) -> str:
    rng = random.Random()
    star = rng.randrange(5, 25)
    method = rng.choices(range(4), weights=(91, 5, 3, 1))[0]
    extend = 0

    if method == 0b0000_0001:
        star = 50
    elif method == 0b0000_0010:
        star = 101
    elif method == 0b0000_0011:
        extend = rng.randrange(100, 200)

    reward = 0
    current = today()
    async with session_scope() as db:
        stmt = select(StarDailyBonus.owner_id).where(
            StarDailyBonus.owner_id == owner_id,
            StarDailyBonus.reward_date == current,
        )
        first = await db.scalar(stmt) is None
        if first:
            db.add(StarDailyBonus(owner_id=owner_id, reward_date=current))

    reply = f"迪拉熊奖励你{star}颗★mai~"
    if method & 0b1111 == 0b0010:
        reply += "ALL PERFECT＋！"
    elif method & 0b1111 == 0b0011:
        reply += f"人品大爆发，迪拉熊额外给你{extend}颗★哦~"
    if first:
        reward = rng.randrange(50, 100)
        reply += f"今日首次奖励，迪拉熊额外给你{reward}颗★哦~"
    return reply
