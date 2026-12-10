"""机厅数据访问，语义对齐旧仓 plugins/maimai/queue/database.py。

旧库的 ArcadeBinding 以 group_hash 为键；新库已迁到内部 groups.id 外键。
日切仍按 UTC+4（旧 ArcadeManager.reset 的规则），与展示时区无关。
"""

from __future__ import annotations

import secrets
from datetime import UTC, date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from dxkuma_bot.adapters.db.models import (
    Arcade,
    ArcadeAlias,
    ArcadeBinding,
    ArcadeLastAction,
    GroupIdentity,
    Identity,
)

ACTION_TIMEZONE = timezone(timedelta(hours=4))
MAX_COUNT = 50


def _now() -> datetime:
    return datetime.now(UTC)


def _action_date(value: datetime) -> date:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(ACTION_TIMEZONE).date()


async def _reset_if_stale(
    session: AsyncSession, arcade: Arcade, last: ArcadeLastAction | None
) -> None:
    if last is None:
        return
    if _action_date(last.action_time) >= _action_date(_now()):
        return
    arcade.action_times = 0
    if arcade.count > 0:
        last.before_count = arcade.count
        last.action_time = _now()
        arcade.count = 0


async def get_arcade_id(session: AsyncSession, name: str) -> str | None:
    return await session.scalar(
        select(Arcade.arcade_id).where(Arcade.name == name)
    )


async def create(session: AsyncSession, name: str) -> str | None:
    if await get_arcade_id(session, name):
        return None
    arcade_id = secrets.token_urlsafe(15)
    try:
        async with session.begin_nested():
            session.add(
                Arcade(
                    arcade_id=arcade_id,
                    name=name,
                    count=0,
                    action_times=0,
                )
            )
            await session.flush()
    except IntegrityError:
        return None
    return arcade_id


async def bind(
    session: AsyncSession, group_id: int, arcade_id: str
) -> bool:
    exists = await session.scalar(
        select(ArcadeBinding.id).where(
            ArcadeBinding.arcade_id == arcade_id,
            ArcadeBinding.group_id == group_id,
        )
    )
    if exists:
        return False
    try:
        async with session.begin_nested():
            session.add(
                ArcadeBinding(arcade_id=arcade_id, group_id=group_id)
            )
            await session.flush()
    except IntegrityError:
        return False
    return True


async def unbind(
    session: AsyncSession, group_id: int, arcade_id: str
) -> bool:
    binding = await session.scalar(
        select(ArcadeBinding).where(
            ArcadeBinding.arcade_id == arcade_id,
            ArcadeBinding.group_id == group_id,
        )
    )
    if binding is None:
        return False
    await session.delete(binding)
    await session.flush()

    remaining = await session.scalar(
        select(ArcadeBinding.id).where(ArcadeBinding.arcade_id == arcade_id)
    )
    if remaining is not None:
        return True

    last = await session.get(ArcadeLastAction, arcade_id)
    if last is not None:
        await session.delete(last)
    aliases = await session.scalars(
        select(ArcadeAlias).where(ArcadeAlias.arcade_id == arcade_id)
    )
    for alias in aliases:
        await session.delete(alias)
    arcade = await session.get(Arcade, arcade_id)
    if arcade is not None:
        await session.delete(arcade)
    await session.flush()
    return True


async def bound_ids(session: AsyncSession, group_id: int) -> list[str]:
    rows = await session.scalars(
        select(ArcadeBinding.arcade_id).where(
            ArcadeBinding.group_id == group_id
        )
    )
    return list(rows)


async def search_bound(
    session: AsyncSession, group_id: int, word: str
) -> list[str]:
    ids = await bound_ids(session, group_id)
    if not ids:
        return []
    names = {
        row.arcade_id: row.name
        for row in await session.scalars(
            select(Arcade).where(Arcade.arcade_id.in_(ids))
        )
    }
    aliases: dict[str, list[str]] = {}
    for row in await session.scalars(
        select(ArcadeAlias).where(ArcadeAlias.arcade_id.in_(ids))
    ):
        aliases.setdefault(row.arcade_id, []).append(row.alias)

    matched: list[str] = []
    for arcade_id in ids:
        if arcade_id not in names:
            continue
        if word in aliases.get(arcade_id, []):
            matched.append(arcade_id)
        if word == names[arcade_id]:
            matched.append(arcade_id)
    return matched


async def fuzzy_search(session: AsyncSession, word: str) -> list[str]:
    alias_ids = await session.scalars(
        select(ArcadeAlias.arcade_id).where(ArcadeAlias.alias == word)
    )
    found = list(alias_ids)
    if found:
        return found
    name_ids = await session.scalars(
        select(Arcade.arcade_id).where(Arcade.name.ilike(f"%{word}%"))
    )
    return list(name_ids)


async def add_alias(
    session: AsyncSession, arcade_id: str, alias: str
) -> bool:
    exists = await session.scalar(
        select(ArcadeAlias.id).where(
            ArcadeAlias.arcade_id == arcade_id,
            ArcadeAlias.alias == alias,
        )
    )
    if exists:
        return False
    try:
        async with session.begin_nested():
            session.add(ArcadeAlias(arcade_id=arcade_id, alias=alias))
            await session.flush()
    except IntegrityError:
        return False
    return True


async def remove_alias(
    session: AsyncSession, arcade_id: str, alias: str
) -> bool:
    row = await session.scalar(
        select(ArcadeAlias).where(
            ArcadeAlias.arcade_id == arcade_id,
            ArcadeAlias.alias == alias,
        )
    )
    if row is None:
        return False
    await session.delete(row)
    await session.flush()
    return True


async def _display_identities(
    session: AsyncSession, arcade_ids: list[str]
) -> dict[str, dict[str, str | None]]:
    result: dict[str, dict[str, str | None]] = {}
    for arcade_id in arcade_ids:
        last = await session.get(ArcadeLastAction, arcade_id)
        group_external = None
        operator_external = None
        if last is not None:
            if last.group_id is not None:
                group_external = await session.scalar(
                    select(GroupIdentity.external_id).where(
                        GroupIdentity.group_id == last.group_id
                    )
                )
            if last.operator_id is not None:
                operator_external = await session.scalar(
                    select(Identity.external_id).where(
                        Identity.user_id == last.operator_id
                    )
                )
        result[arcade_id] = {
            "group": group_external,
            "operator": operator_external,
        }
    return result


async def get_arcades(
    session: AsyncSession, arcade_ids: list[str]
) -> list[dict]:
    if not arcade_ids:
        return []
    records = {
        row.arcade_id: row
        for row in await session.scalars(
            select(Arcade).where(Arcade.arcade_id.in_(arcade_ids))
        )
    }
    if not records:
        return []

    last_actions = {
        row.arcade_id: row
        for row in await session.scalars(
            select(ArcadeLastAction).where(
                ArcadeLastAction.arcade_id.in_(records)
            )
        )
    }
    for arcade_id, arcade in records.items():
        await _reset_if_stale(session, arcade, last_actions.get(arcade_id))

    aliases: dict[str, list[str]] = {}
    for row in await session.scalars(
        select(ArcadeAlias).where(ArcadeAlias.arcade_id.in_(records))
    ):
        aliases.setdefault(row.arcade_id, []).append(row.alias)

    identities = await _display_identities(session, list(records))
    results: list[dict] = []
    for arcade_id in arcade_ids:
        arcade = records.get(arcade_id)
        if arcade is None:
            continue
        last = last_actions.get(arcade_id)
        last_action = None
        if last is not None:
            shown = identities.get(arcade_id, {})
            last_action = {
                "time": last.action_time,
                "before": last.before_count,
                "group": shown.get("group"),
                "operator": shown.get("operator"),
            }
        results.append(
            {
                "id": arcade.arcade_id,
                "name": arcade.name,
                "count": arcade.count,
                "action_times": arcade.action_times,
                "last_action": last_action,
                "aliases": aliases.get(arcade_id, []),
            }
        )
    return results


async def _upsert_last_action(
    session: AsyncSession,
    arcade_id: str,
    at: datetime,
    before_count: int,
    group_id: int,
    operator_id: int,
) -> None:
    last = await session.get(ArcadeLastAction, arcade_id)
    if last is None:
        session.add(
            ArcadeLastAction(
                arcade_id=arcade_id,
                group_id=group_id,
                operator_id=operator_id,
                action_time=at,
                before_count=before_count,
            )
        )
        await session.flush()
        return
    last.group_id = group_id
    last.operator_id = operator_id
    last.action_time = at
    last.before_count = before_count
    await session.flush()


async def _arcade_data(session: AsyncSession, arcade: Arcade) -> dict:
    data = await get_arcades(session, [arcade.arcade_id])
    return data[0] if data else {}


async def do_action(
    session: AsyncSession,
    arcade_id: str,
    action: str,
    group_id: int,
    operator_id: int,
    at: datetime,
    num: int,
) -> dict:
    arcade = await session.get(Arcade, arcade_id)
    if arcade is None:
        return {}
    await _reset_if_stale(
        session, arcade, await session.get(ArcadeLastAction, arcade_id)
    )

    before = arcade.count
    match action:
        case "add":
            if before + num > MAX_COUNT:
                return await _arcade_data(session, arcade)
            arcade.count = before + num
        case "reduce":
            if before - num < 0:
                return await _arcade_data(session, arcade)
            arcade.count = before - num
        case "set":
            if num < 0 or num > MAX_COUNT or before == num:
                return await _arcade_data(session, arcade)
            arcade.count = num
        case _:
            return await _arcade_data(session, arcade)

    arcade.action_times += 1
    await _upsert_last_action(
        session, arcade_id, at, before, group_id, operator_id
    )
    return await _arcade_data(session, arcade)
