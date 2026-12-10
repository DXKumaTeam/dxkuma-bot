"""猜歌参与次数（排行榜上榜门槛），对齐旧仓 wordle/times.py。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dxkuma_bot.adapters.db.models import WordleTime

MIN_GAMES = 10
WINDOW = timedelta(days=7)


def _now() -> datetime:
    return datetime.now(UTC)


class WordleTimes:
    async def add(
        self, session: AsyncSession, owner_id: int, when: int
    ) -> None:
        session.add(
            WordleTime(
                owner_id=owner_id,
                created_at=datetime.fromtimestamp(when, UTC),
            )
        )
        await session.flush()

    async def check_available(
        self, session: AsyncSession, owner_id: int
    ) -> bool:
        since = _now() - WINDOW
        count = await session.scalar(
            select(func.count(WordleTime.id)).where(
                WordleTime.owner_id == owner_id,
                WordleTime.created_at >= since,
            )
        )
        return (count or 0) > MIN_GAMES - 1

    async def check_available_bulk(
        self, session: AsyncSession, owner_ids: Sequence[int]
    ) -> set[int]:
        if not owner_ids:
            return set()
        since = _now() - WINDOW
        rows = await session.scalars(
            select(WordleTime.owner_id)
            .where(
                WordleTime.owner_id.in_(owner_ids),
                WordleTime.created_at >= since,
            )
            .group_by(WordleTime.owner_id)
            .having(func.count() > MIN_GAMES - 1)
        )
        return set(rows)


wordle_times = WordleTimes()
