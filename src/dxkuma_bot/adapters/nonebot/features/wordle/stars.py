"""猜歌奖励星星，沿用旧仓 stars.give_rewards 的概率与上限。"""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import numpy as np
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from dxkuma_bot.adapters.db.models import (
    StarAction,
    StarBalance,
    StarDailyBonus,
)
from dxkuma_bot.config import settings

INITIAL_STAR_BALANCE = 101
MAX_STAR_BALANCE = 5000
DAILY_BONUS_CAUSE = "签到"


def _local_date(time: int) -> date:
    return datetime.fromtimestamp(time, UTC).astimezone(
        ZoneInfo(settings.timezone)
    ).date()


async def _claim_daily_bonus(
    session: AsyncSession, owner_id: int, time: int
) -> bool:
    reward_date = _local_date(time)
    exists = await session.scalar(
        select(StarDailyBonus.owner_id).where(
            StarDailyBonus.owner_id == owner_id,
            StarDailyBonus.reward_date == reward_date,
        )
    )
    if exists is not None:
        return False
    try:
        async with session.begin_nested():
            session.add(
                StarDailyBonus(
                    owner_id=owner_id, reward_date=reward_date
                )
            )
            await session.flush()
    except IntegrityError:
        return False
    return True


async def _balance_row(
    session: AsyncSession, owner_id: int
) -> StarBalance:
    row = await session.get(StarBalance, owner_id)
    if row is None:
        try:
            async with session.begin_nested():
                row = StarBalance(
                    owner_id=owner_id, balance=INITIAL_STAR_BALANCE
                )
                session.add(row)
                await session.flush()
        except IntegrityError:
            row = await session.get(StarBalance, owner_id)
        assert row is not None
    return row


async def _record(
    session: AsyncSession,
    owner_id: int,
    before: int,
    after: int,
    cause: str,
    time: int,
) -> None:
    session.add(
        StarAction(
            owner_id=owner_id,
            before=before,
            after=after,
            cause=cause,
            created_at=datetime.fromtimestamp(time, UTC),
        )
    )
    await session.flush()


async def apply_change(
    session: AsyncSession, owner_id: int, num: int, cause: str, time: int
) -> bool:
    if num == 0:
        return True
    row = await _balance_row(session, owner_id)
    if row.is_infinite:
        await _record(session, owner_id, row.balance, row.balance, cause, time)
        return True
    before = row.balance
    row.balance = min(row.balance + num, MAX_STAR_BALANCE)
    await session.flush()
    await _record(session, owner_id, before, row.balance, cause, time)
    return True


async def give_rewards(
    session: AsyncSession,
    owner_id: int,
    low: int,
    high: int,
    cause: str,
    time: int,
) -> tuple[int, int, int, int]:
    rng = np.random.default_rng()
    star = int(rng.integers(low, high))
    method = int(rng.choice(range(0b0000_0100), p=[0.91, 0.05, 0.03, 0.01]))
    first = await _claim_daily_bonus(session, owner_id, time)
    reward = 0
    extend = 0
    if method == 0b0000_0001:
        star = 50
    elif method == 0b0000_0010:
        star = 101
    elif method == 0b0000_0011:
        extend = int(rng.integers(100, 200))

    if first:
        reward = int(rng.integers(50, 100))
        await apply_change(session, owner_id, reward, DAILY_BONUS_CAUSE, time)
        method |= 0b0001_0000

    await apply_change(session, owner_id, star + extend, cause, time)
    return star, method, extend, reward
