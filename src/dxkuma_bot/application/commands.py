from __future__ import annotations

from collections.abc import Awaitable, Callable

from nonebot.adapters.qq import Bot, Event
from nonebot_plugin_uninfo import SceneType, Session

from dxkuma_bot.adapters.db import repo
from dxkuma_bot.adapters.db.repo import session_scope
from dxkuma_bot.adapters.nonebot.ctx import Ctx
from dxkuma_bot.adapters.nonebot.send import SendContext
from dxkuma_bot.application.registry import Entry, Scene, registry
from dxkuma_bot.config import settings

Handler = Callable[[Ctx, dict[str, str]], Awaitable[None]]

handlers: dict[str, Handler] = {}


def command(entry: Entry):
    registry.entry(entry)

    def wrap(func: Handler) -> Handler:
        handlers[entry.id] = func
        return func

    return wrap


def strip_prefix(text: str) -> tuple[str, bool]:
    for prefix in settings.command_start_set:
        if text.startswith(prefix):
            return text[len(prefix) :].lstrip(), True
    return text.strip(), False


def _candidates(text: str, *, scene: Scene) -> tuple[str, list[Entry]]:
    body, used_prefix = strip_prefix(text)
    entries = [e for e in registry.entries() if scene in e.scenes]
    return body, [e for e in entries if used_prefix or e.bypass_prefix]


async def build_ctx(bot: Bot, session: Session, event: Event) -> Ctx:
    if session.scene.type == SceneType.GROUP:
        group_openid = session.scene.id
        scene = Scene.GROUP
    else:
        group_openid = None
        scene = Scene.C2C
    openid = session.user.id
    author = getattr(event, "author", None)
    name = (
        getattr(author, "member_nickname", None)
        or getattr(author, "username", None)
        or session.user.name
        or ""
    )
    avatar = session.user.avatar or getattr(author, "avatar", None)
    async with session_scope() as db:
        user = await repo.resolve_user(db, openid)
        group = await repo.resolve_group(db, group_openid) if group_openid else None
        await repo.remember_profile(db, user, name, avatar)
        user_id = user.id
        group_id = group.id if group else None
        is_admin = user.is_admin
        display_name = user.display_name
        avatar_url = user.avatar_url
    send = SendContext(
        bot=bot,
        event=event,
        openid=openid,
        group_openid=group_openid,
        scene=scene.value,
    )
    return Ctx(
        bot=bot,
        event=event,
        scene=scene.value,
        openid=openid,
        group_openid=group_openid,
        user_id=user_id,
        group_id=group_id,
        send=send,
        is_admin=is_admin,
        display_name=display_name,
        avatar_url=avatar_url,
    )


def find_intent(text: str, *, scene: Scene, to_me: bool = False) -> Entry | None:
    body, candidates = _candidates(text, scene=scene)
    if not candidates and not to_me:
        return None
    if to_me:
        allowed = [e for e in registry.entries() if scene in e.scenes]
    else:
        allowed = candidates
    for entry in allowed:
        if registry.intent_matches(entry, body):
            return entry
    return None


async def dispatch(ctx: Ctx, text: str, *, to_me: bool = False) -> bool:
    entry = find_intent(text, scene=Scene(ctx.scene), to_me=to_me)
    if entry is None:
        return False
    if entry.admin and not ctx.is_admin:
        await ctx.send.text("这个按钮/指令只有管理员能用哦~")
        return True
    body, _ = strip_prefix(text)
    params = registry.parse_body(entry, body)
    if params is None:
        missing = next((p for p in entry.params if p.required), None)
        await ctx.send.text(missing.error if missing else entry.trailing_error)
        return True
    handler = handlers.get(entry.id)
    if handler is None:
        return False
    async with session_scope() as db:
        await repo.log_behavior(db, ctx.user_id, entry.id, "", text)
    import inspect

    if len(inspect.signature(handler).parameters) >= 3:
        from nonebot_plugin_alconna import UniMessage

        msg = await UniMessage.generate(  # ty: ignore[missing-attribute]
            event=ctx.event, bot=ctx.bot
        )
        await handler(ctx, params, msg)  # ty: ignore[too-many-positional-arguments]
    else:
        await handler(ctx, params)
    return True
