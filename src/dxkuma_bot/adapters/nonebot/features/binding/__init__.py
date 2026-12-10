from __future__ import annotations

import asyncio
import contextlib
import hashlib
import secrets
from pathlib import Path

from nonebot import get_driver, logger
from nonebot_plugin_alconna import At, UniMsg
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from dxkuma_bot.adapters.db import repo
from dxkuma_bot.adapters.db.models import BootstrapToken
from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.http.lemonkuma import lemon_client
from dxkuma_bot.application import actions, commands, menus
from dxkuma_bot.application.registry import Button, Entry, MenuPage, Param, registry
from dxkuma_bot.config import settings

POLL_LIMIT = 30
_polls: dict[int, asyncio.Task] = {}

registry.page(
    MenuPage(
        id="page.binding",
        title="玩家账号绑定",
        buttons=(
            Button(action="enter", label="开始绑定", enter_text="绑定"),
            Button(action="enter", label="解除绑定", enter_text="解绑"),
            Button(action="status", label="绑定状态"),
            menus.nav_button("返回", "page.settings"),
        ),
    )
)


def subject_ref(user_id: int) -> str:
    client_id = settings.lemonkuma_client_id
    digest = hashlib.sha256(f"{client_id}:{user_id}".encode()).hexdigest()
    return f"ref:{digest}"


def mask_qq(qq: str) -> str:
    if len(qq) >= 7:
        return f"QQ {qq[:2]}****{qq[-2:]}"
    return f"QQ {qq}"


@commands.command(
    Entry(
        id="binding.bind",
        title="绑定",
        aliases=(r"绑定", r"发起绑定", r"绑定验证码"),
        bypass_prefix=True,
        panel=True,
        panel_text="绑定",
    )
)
async def _bind(ctx, params) -> None:  # type: ignore[no-untyped-def]
    async with session_scope() as db:
        binding = await repo.get_binding(db, ctx.user_id)
        if binding.status == "bound":
            await ctx.send.text("你已经绑定过啦，不用重复绑定mai~")
            return
        config = await repo.get_config(db, ctx.user_id)
        label = mask_qq(config.legacy_qq_id) if config.legacy_qq_id else None
    ref = subject_ref(ctx.user_id)
    try:
        start = await lemon_client.device_authorization(ref, label=label)
    except Exception:
        await ctx.send.text("暂时连不上查分服务，稍后再试试吧~")
        return
    message_id = await ctx.send.send(
        markdown=(
            "请在 5 分钟内打开下面的链接完成授权：\r\n"
            f"{start.verification_uri}\r\n"
            f"授权码：**{start.user_code}**\r\n"
            "授权完成后迪拉熊会自动告诉你~"
        ),
        at_sender=True,
    )
    task = _polls.pop(ctx.user_id, None)
    if task:
        task.cancel()
    _polls[ctx.user_id] = asyncio.create_task(
        _poll(ctx, start.device_code, message_id)
    )


async def _poll(ctx, device_code: str, message_id: str | None) -> None:  # type: ignore[no-untyped-def]
    interval = 5
    for _ in range(POLL_LIMIT):
        await asyncio.sleep(interval)
        try:
            result = await lemon_client.poll_device(device_code)
        except Exception:
            continue
        if result == "slow_down":
            interval = min(interval + 5, 10)
            continue
        if result == "pending":
            continue
        if result is None:
            await ctx.send.recall(message_id)
            await ctx.send.text("授权超时或被取消啦，重新发送「绑定」再来一次吧~")
            return
        async with session_scope() as db:
            await repo.set_binding(
                db, ctx.user_id, subject_ref=subject_ref(ctx.user_id), status="bound"
            )
        await ctx.send.recall(message_id)
        await ctx.send.text("绑定成功啦，现在可以查询成绩了mai~")
        return
    await ctx.send.recall(message_id)
    await ctx.send.text("授权超时啦，重新发送「绑定」再来一次吧~")


@commands.command(
    Entry(
        id="binding.unbind",
        title="解绑",
        aliases=(r"解绑",),
        bypass_prefix=True,
        panel=True,
        panel_text="解绑",
    )
)
async def _unbind(ctx, params) -> None:  # type: ignore[no-untyped-def]
    async with session_scope() as db:
        binding = await repo.get_binding(db, ctx.user_id)
        if binding.status != "bound":
            await ctx.send.text("你还没有绑定哦~")
            return
        ref = binding.subject_ref
        await repo.set_binding(db, ctx.user_id, subject_ref=None, status="unbound")
    if ref:
        with contextlib.suppress(Exception):
            await lemon_client.revoke(ref)
    await ctx.send.text("已经解绑啦，之后可以重新绑定~")


@commands.command(
    Entry(
        id="binding.status",
        title="绑定状态",
        aliases=(r"绑定状态",),
        bypass_prefix=True,
    )
)
async def _status(ctx, params) -> None:  # type: ignore[no-untyped-def]
    async with session_scope() as db:
        binding = await repo.get_binding(db, ctx.user_id)
    if binding.status == "bound":
        await ctx.send.text("已经绑定啦，可以正常查询成绩~")
    else:
        await ctx.send.text("还没有绑定，发送「绑定」完成授权吧~")


@actions.action("page.binding", "status")
async def _status_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _status(ctx, {})


@commands.command(
    Entry(
        id="binding.claim_admin",
        title="认领管理员",
        aliases=(r"认领管理员",),
        params=(Param("token", r"\S+", error="要把令牌一起发过来哦~"),),
        bypass_prefix=True,
    )
)
async def _claim_admin(ctx, params) -> None:  # type: ignore[no-untyped-def]
    async with session_scope() as db:
        token = await db.scalar(
            select(BootstrapToken).where(BootstrapToken.token == params["token"])
        )
        if token is None:
            await ctx.send.text("令牌不对或者已经被用过啦mai~")
            return
        user = await repo.resolve_user(db, ctx.openid)
        user.is_admin = True
        await db.delete(token)
    await ctx.send.text("认领成功，你现在是管理员啦mai~")


@commands.command(
    Entry(
        id="binding.grant_admin",
        title="授权管理员",
        aliases=(r"授权管理员",),
        bypass_prefix=True,
        admin=True,
    )
)
async def _grant_admin(ctx, params, msg: UniMsg) -> None:  # type: ignore[no-untyped-def]
    target = None
    for seg in msg:
        if isinstance(seg, At) and seg.flag == "user" and seg.target != ctx.openid:
            target = seg.target
            break
    if target is None:
        await ctx.send.text("要 @ 一下你想授权成管理员的人哦mai~")
        return
    async with session_scope() as db:
        user = await repo.resolve_user(db, target)
        user.is_admin = True
    await ctx.send.text("好嘞，已经把他设成管理员了mai~")


@get_driver().on_startup
async def _bootstrap() -> None:
    try:
        async with session_scope() as db:
            admins = await repo.admin_users(db)
            if admins:
                return
            exists = await db.scalar(select(BootstrapToken.id))
            if exists:
                return
            token = secrets.token_urlsafe(24)
            db.add(BootstrapToken(token=token))
    except SQLAlchemyError:
        logger.warning("数据库还没就绪，跳过管理员引导检查")
        return
    logger.warning(
        f"当前没有任何管理员，引导令牌：{token}"
        f"（发送「认领管理员 {token}」兑换为第一个管理员）"
    )
    path = Path(settings.bootstrap_token_file)
    await asyncio.to_thread(path.write_text, token, encoding="utf-8")
