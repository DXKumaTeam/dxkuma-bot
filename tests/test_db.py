from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from dxkuma_bot.adapters.db import models  # noqa: F401
from dxkuma_bot.adapters.db.models import Model
from dxkuma_bot.adapters.db.repo import (
    get_binding,
    remember_profile,
    resolve_group,
    resolve_user,
    set_binding,
    subject_ref_for,
)


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Model.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


@pytest.mark.asyncio
async def test_resolve_is_stable(session: AsyncSession) -> None:
    first = await resolve_user(session, "openid-1")
    second = await resolve_user(session, "openid-1")
    assert first.id == second.id
    assert first.id != (await resolve_user(session, "openid-2")).id


@pytest.mark.asyncio
async def test_group_identity(session: AsyncSession) -> None:
    group = await resolve_group(session, "group-openid")
    assert (await resolve_group(session, "group-openid")).id == group.id


@pytest.mark.asyncio
async def test_remember_profile_keeps_last_non_empty(session: AsyncSession) -> None:
    user = await resolve_user(session, "openid")
    await remember_profile(session, user, "小明", "https://avatar")
    assert user.display_name == "小明"
    assert user.avatar_url == "https://avatar"
    await remember_profile(session, user, "", None)
    assert user.display_name == "小明"
    assert user.avatar_url == "https://avatar"


@pytest.mark.asyncio
async def test_binding_state(session: AsyncSession) -> None:
    user = await resolve_user(session, "openid")
    binding = await get_binding(session, user.id)
    assert binding.status == "unbound"
    await set_binding(session, user.id, subject_ref="ref:abc", status="bound")
    assert await subject_ref_for(session, user.id) == "ref:abc"
