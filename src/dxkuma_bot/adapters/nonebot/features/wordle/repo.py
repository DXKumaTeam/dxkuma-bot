"""猜歌局数据访问，适配新库 wordle_* 模型。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import Enum

import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dxkuma_bot.adapters.db.models import (
    WordleGame,
    WordleGameContent,
    WordleOpenedChar,
    WordlePart,
    WordleTip,
)

from . import songs

GAME_TTL = timedelta(hours=12)
CONTENTS = 5
GROUP_CHAR_LIMIT = 100
USER_CHAR_LIMIT = 20


class OpenCharStatus(Enum):
    SUCCESS = 0
    EXIST = 1
    NOT_GAMING = 2
    GROUP_LIMIT = 3
    USER_LIMIT = 4


def _now() -> datetime:
    return datetime.now(UTC)


def _expired(record: WordleGame) -> bool:
    updated = record.updated_at
    if updated is None:
        return True
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=UTC)
    return _now() - updated > GAME_TTL


async def _purge(session: AsyncSession, record: WordleGame) -> None:
    ids = list(
        await session.scalars(
            select(WordleGameContent.id).where(
                WordleGameContent.group_id == record.group_id
            )
        )
    )
    if ids:
        await session.execute(
            delete(WordleTip).where(WordleTip.game_content_id.in_(ids))
        )
        await session.execute(
            delete(WordlePart).where(WordlePart.game_content_id.in_(ids))
        )
    await session.execute(
        delete(WordleGameContent).where(
            WordleGameContent.group_id == record.group_id
        )
    )
    await session.execute(
        delete(WordleOpenedChar).where(
            WordleOpenedChar.group_id == record.group_id
        )
    )
    await session.delete(record)
    await session.flush()


async def get_active(
    session: AsyncSession, group_id: int
) -> WordleGame | None:
    record = await session.get(WordleGame, group_id)
    if record is None:
        return None
    if _expired(record):
        await _purge(session, record)
        return None
    return record


async def _generate_contents() -> list[dict]:
    rng = np.random.default_rng()
    song_list = await songs.fetch_song_list()
    picks = rng.choice(len(song_list["songs"]), CONTENTS, replace=True)
    contents: list[dict] = []
    for index, pick in enumerate(picks, start=1):
        song = song_list["songs"][int(pick)]
        contents.append(
            {
                "index": index,
                "title": song["title"],
                "song_id": song["id"],
            }
        )
    return contents


async def start(session: AsyncSession, group_id: int) -> dict:
    record = await get_active(session, group_id)
    if record is not None:
        return await build_data(session, group_id)

    contents = await _generate_contents()
    record = WordleGame(group_id=group_id, updated_at=_now())
    session.add(record)
    await session.flush()
    for content in contents:
        session.add(
            WordleGameContent(
                group_id=group_id,
                index=content["index"],
                title=content["title"],
                song_id=content["song_id"],
                is_correct=False,
                pic_count=0,
                aud_count=0,
                opc_count=0,
            )
        )
    await session.flush()
    return await build_data(session, group_id)


async def get_data(
    session: AsyncSession, group_id: int
) -> dict | None:
    record = await get_active(session, group_id)
    if record is None:
        return None
    return await build_data(session, group_id)


async def game_over(session: AsyncSession, group_id: int) -> dict | None:
    record = await session.get(WordleGame, group_id)
    if record is None:
        return None
    data = await build_data(session, group_id)
    await _purge(session, record)
    return data


async def build_data(session: AsyncSession, group_id: int) -> dict:
    opened = list(
        await session.scalars(
            select(WordleOpenedChar.char).where(
                WordleOpenedChar.group_id == group_id
            )
        )
    )
    records = list(
        await session.scalars(
            select(WordleGameContent)
            .where(WordleGameContent.group_id == group_id)
            .order_by(WordleGameContent.index)
        )
    )
    ids = [record.id for record in records]
    tips: dict[int, list[str]] = {}
    parts: dict[int, list[int]] = {}
    if ids:
        for content_id, tip in await session.execute(
            select(WordleTip.game_content_id, WordleTip.tip).where(
                WordleTip.game_content_id.in_(ids)
            )
        ):
            tips.setdefault(content_id, []).append(tip)
        for content_id, owner_id in await session.execute(
            select(WordlePart.game_content_id, WordlePart.owner_id).where(
                WordlePart.game_content_id.in_(ids)
            )
        ):
            parts.setdefault(content_id, []).append(owner_id)

    return {
        "opened_chars": opened,
        "game_contents": [
            {
                "index": record.index,
                "title": record.title,
                "song_id": record.song_id,
                "is_correct": record.is_correct,
                "tips": tips.get(record.id, []),
                "pic_times": record.pic_count,
                "aud_times": record.aud_count,
                "opc_times": record.opc_count,
                "parts": parts.get(record.id, []),
            }
            for record in records
        ],
    }


async def _participant(
    session: AsyncSession, content: WordleGameContent, owner_id: int
) -> None:
    exists = await session.scalar(
        select(WordlePart.id).where(
            WordlePart.game_content_id == content.id,
            WordlePart.owner_id == owner_id,
        )
    )
    if exists is None:
        session.add(
            WordlePart(game_content_id=content.id, owner_id=owner_id)
        )
        await session.flush()


async def add_participant(
    session: AsyncSession, group_id: int, index: int, owner_id: int
) -> bool:
    content = await _content(session, group_id, index)
    if content is None:
        return False
    await _participant(session, content, owner_id)
    await _touch(session, group_id)
    return True


async def _content(
    session: AsyncSession, group_id: int, index: int
) -> WordleGameContent | None:
    return await session.scalar(
        select(WordleGameContent).where(
            WordleGameContent.group_id == group_id,
            WordleGameContent.index == index,
        )
    )


async def _touch(session: AsyncSession, group_id: int) -> None:
    record = await session.get(WordleGame, group_id)
    if record is not None:
        record.updated_at = _now()


async def add_tip(
    session: AsyncSession, group_id: int, index: int, tip: str
) -> bool:
    content = await _content(session, group_id, index)
    if content is None:
        return False
    exists = await session.scalar(
        select(WordleTip.id).where(
            WordleTip.game_content_id == content.id,
            WordleTip.tip == tip,
        )
    )
    if exists is None:
        session.add(WordleTip(game_content_id=content.id, tip=tip))
        await session.flush()
    await _touch(session, group_id)
    return True


async def increment_counter(
    session: AsyncSession, group_id: int, index: int, field: str
) -> bool:
    content = await _content(session, group_id, index)
    if content is None:
        return False
    match field:
        case "pic_times":
            content.pic_count += 1
        case "aud_times":
            content.aud_count += 1
        case "opc_times":
            content.opc_count += 1
        case _:
            return False
    await _touch(session, group_id)
    return True


async def mark_correct(
    session: AsyncSession, group_id: int, index: int
) -> bool:
    content = await _content(session, group_id, index)
    if content is None:
        return False
    content.is_correct = True
    await _touch(session, group_id)
    return True


async def open_char(
    session: AsyncSession, group_id: int, char: str, owner_id: int
) -> tuple[OpenCharStatus, dict | None]:
    record = await get_active(session, group_id)
    if record is None:
        return OpenCharStatus.NOT_GAMING, None

    group_count = await session.scalar(
        select(func.count(WordleOpenedChar.id)).where(
            WordleOpenedChar.group_id == group_id
        )
    )
    if (group_count or 0) >= GROUP_CHAR_LIMIT:
        return OpenCharStatus.GROUP_LIMIT, None
    user_count = await session.scalar(
        select(func.count(WordleOpenedChar.id)).where(
            WordleOpenedChar.group_id == group_id,
            WordleOpenedChar.owner_id == owner_id,
        )
    )
    if (user_count or 0) >= USER_CHAR_LIMIT:
        return OpenCharStatus.USER_LIMIT, None

    chars: list[str] = [char.casefold()]
    for reading in songs.readings(char):
        folded = reading.casefold()
        if folded not in chars:
            chars.append(folded)

    existing = set(
        await session.scalars(
            select(WordleOpenedChar.char).where(
                WordleOpenedChar.group_id == group_id,
                WordleOpenedChar.char.in_(chars),
            )
        )
    )
    fresh = [value for value in chars if value not in existing]
    if not fresh:
        return OpenCharStatus.EXIST, None

    for value in fresh:
        session.add(
            WordleOpenedChar(
                group_id=group_id, char=value, owner_id=owner_id
            )
        )
    await session.flush()

    contents = list(
        await session.scalars(
            select(WordleGameContent).where(
                WordleGameContent.group_id == group_id
            )
        )
    )
    for content in contents:
        title = content.title.casefold()
        if any(value in title for value in chars):
            await _participant(session, content, owner_id)
            content.opc_count += 1
    record.updated_at = _now()
    await session.flush()
    return OpenCharStatus.SUCCESS, await build_data(session, group_id)
