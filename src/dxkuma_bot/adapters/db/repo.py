from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from nonebot_plugin_orm import get_session
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dxkuma_bot.adapters.db.models import (
    BehaviorLog,
    Group,
    GroupIdentity,
    Identity,
    User,
    UserBinding,
    UserConfig,
)
from dxkuma_bot.infra.hashing import get_hash_hexdigest

PLATFORM = "qqapi"


async def resolve_user(session: AsyncSession, openid: str) -> User:
    identity = await session.get(Identity, (PLATFORM, openid))
    if identity:
        user = await session.get(User, identity.user_id)
        if user:
            return user
    user = User()
    session.add(user)
    await session.flush()
    session.add(Identity(platform=PLATFORM, external_id=openid, user_id=user.id))
    await session.flush()
    return user


async def remember_profile(
    session: AsyncSession, user: User, name: str, avatar: str | None
) -> None:
    if name and user.display_name != name:
        user.display_name = name
    if avatar and user.avatar_url != avatar:
        user.avatar_url = avatar
    if session.is_modified(user):
        await session.flush()


async def resolve_group(session: AsyncSession, group_openid: str) -> Group:
    identity = await session.get(GroupIdentity, (PLATFORM, group_openid))
    if identity:
        group = await session.get(Group, identity.group_id)
        if group:
            return group
    group = Group()
    session.add(group)
    await session.flush()
    session.add(
        GroupIdentity(platform=PLATFORM, external_id=group_openid, group_id=group.id)
    )
    await session.flush()
    return group


async def get_config(session: AsyncSession, user_id: int) -> UserConfig:
    config = await session.get(UserConfig, user_id)
    if config is None:
        config = UserConfig(user_id=user_id)
        session.add(config)
        await session.flush()
    return config


async def get_binding(session: AsyncSession, user_id: int) -> UserBinding:
    binding = await session.get(UserBinding, user_id)
    if binding is None:
        binding = UserBinding(user_id=user_id, status="unbound")
        session.add(binding)
        await session.flush()
    return binding


async def set_binding(
    session: AsyncSession,
    user_id: int,
    *,
    subject_ref: str | None,
    status: str,
    label: str | None = None,
) -> None:
    binding = await get_binding(session, user_id)
    binding.subject_ref = subject_ref
    binding.status = status
    if label is not None:
        binding.binding_label = label
    await session.flush()


async def subject_ref_for(session: AsyncSession, user_id: int) -> str | None:
    binding = await get_binding(session, user_id)
    return binding.subject_ref


def user_hash(user_id: int) -> str:
    return get_hash_hexdigest(f"user:{user_id}")


def external_user_hash(openid: str) -> str:
    """gallery_poll 等按平台标识去重的键，与旧库兼容。"""
    return get_hash_hexdigest(openid)


async def log_behavior(
    session: AsyncSession,
    user_id: int,
    command_type: str,
    subcommand: str,
    full_message: str,
) -> None:
    session.add(
        BehaviorLog(
            user_hash=user_hash(user_id),
            command_type=command_type,
            subcommand=subcommand,
            full_message=full_message,
        )
    )


@asynccontextmanager
async def session_scope() -> AsyncGenerator[AsyncSession]:
    async with get_session() as session, session.begin():
        yield session


async def find_user_by_openid(session: AsyncSession, openid: str) -> User | None:
    identity = await session.get(Identity, (PLATFORM, openid))
    if not identity:
        return None
    return await session.get(User, identity.user_id)


async def admin_users(session: AsyncSession) -> list[User]:
    result = await session.scalars(select(User).where(User.is_admin.is_(True)))
    return list(result)
