from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import numpy as np
from nonebot import on_message, on_notice
from nonebot.adapters.qq import Bot, Event
from nonebot.adapters.qq.event import GroupDelRobotEvent
from nonebot_plugin_uninfo import Uninfo
from sqlalchemy.ext.asyncio import AsyncSession

from dxkuma_bot.adapters.db import repo as behavior
from dxkuma_bot.adapters.db.repo import resolve_group, session_scope
from dxkuma_bot.adapters.http.renderer import render_client
from dxkuma_bot.adapters.nonebot.ctx import Ctx
from dxkuma_bot.adapters.nonebot.send import inline_image
from dxkuma_bot.application import actions, commands, menus
from dxkuma_bot.application.registry import (
    Button,
    Entry,
    MenuPage,
    Param,
    Scene,
    registry,
)

from . import game, repo, songs
from .parse import parse_tip_index
from .rank import send_rank, send_rankth

PAGE = "page.wordle"
TIP_ALIASES = r"(?:提示|提醒|信息)"
PIC_ALIASES = r"(?:封面|曲绘|图片?)"
AUD_ALIASES = r"(?:音[乐频]|[乐歌]曲|片段)"
START_ALIASES = r"(?:开始|ks)(?:猜歌|开字母|kzm)"
END_ALIASES = r"(?:结束|跳过|js|tg)(?:猜歌|开字母|kzm)"
RANK_ALIASES = r"(?:猜歌|开字母|kzm)(?:(?:排行)?榜|rank)"
RANKTH_ALIASES = r"(?:猜歌|开字母|kzm)(?:(?:个人)?排名|th)"
INDEX_ERROR = "提示编号要是 1-5 才行mai~"

registry.page(
    MenuPage(
        id=PAGE,
        title="猜歌",
        parent="root.group",
        scenes=frozenset({Scene.GROUP}),
        buttons=(
            Button(action="start", label="开始猜歌", style=4),
            Button(action="tip", label="提示"),
            Button(action="cover", label="封面"),
            Button(action="music", label="音乐"),
            Button(action="rank", label="排行榜"),
            Button(action="rankth", label="我的排名"),
            Button(action="end", label="结束", style=3, modal="确定要结束本局猜歌吗？"),
            Button(action="enter", label="开字母", enter_text="开"),
            menus.nav_button("返回", "root.group"),
        ),
    )
)


@commands.command(
    Entry(
        id="wordle.page",
        title="猜歌",
        aliases=(r"(?:猜歌|开字母|kzm)",),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
        panel=True,
        panel_text="猜歌",
    )
)
async def _page(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await menus.open_page(ctx, PAGE)


def _optional_index() -> tuple[Param, ...]:
    return (
        Param("index", r"[1-5]", required=False, error=INDEX_ERROR),
    )


@commands.command(
    Entry(
        id="wordle.start",
        title="开始猜歌",
        aliases=(START_ALIASES,),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
        panel=True,
        panel_text="开始猜歌",
    )
)
async def _start(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await start_game(ctx)


@commands.command(
    Entry(
        id="wordle.end",
        title="结束猜歌",
        aliases=(END_ALIASES,),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
        panel=True,
        panel_text="结束猜歌",
    )
)
async def _end(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await end_game(ctx)


@commands.command(
    Entry(
        id="wordle.open",
        title="开字母",
        aliases=(r"开(?!始|字母)",),
        params=(
            Param(
                "char",
                r"(?:[a-zA-Z]{1,16}|[^\r\n])",
                error="开后面要接上你想开的字母或字符才行mai~",
            ),
        ),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
        panel=True,
        panel_text="开",
    )
)
async def _open(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await open_char(ctx, params["char"])


@commands.command(
    Entry(
        id="wordle.tip",
        title="提示",
        aliases=(TIP_ALIASES,),
        params=_optional_index(),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
    )
)
async def _tip(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await tip(ctx, parse_tip_index(params.get("index")))


@commands.command(
    Entry(
        id="wordle.cover",
        title="封面",
        aliases=(PIC_ALIASES,),
        params=_optional_index(),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
    )
)
async def _cover(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await cover(ctx, parse_tip_index(params.get("index")))


@commands.command(
    Entry(
        id="wordle.music",
        title="音乐",
        aliases=(AUD_ALIASES,),
        params=_optional_index(),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
    )
)
async def _music(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await music(ctx, parse_tip_index(params.get("index")))


@commands.command(
    Entry(
        id="wordle.rank",
        title="猜歌排行",
        aliases=(RANK_ALIASES,),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
        panel=True,
        panel_text="猜歌榜",
    )
)
async def _rank(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await send_rank(ctx)


@commands.command(
    Entry(
        id="wordle.rankth",
        title="个人排名",
        aliases=(RANKTH_ALIASES,),
        scenes=frozenset({Scene.GROUP}),
        bypass_prefix=True,
    )
)
async def _rankth(ctx, params) -> None:  # type: ignore[no-untyped-def]
    await send_rankth(ctx)


async def start_game(ctx: Ctx) -> None:
    group_id = ctx.group_id
    if group_id is None:
        return
    async with (
        game.locks.setdefault(group_id, asyncio.Lock()),
        session_scope() as session,
    ):
        data = await repo.start(session, group_id)
    await game.send_board(ctx, data)


async def end_game(ctx: Ctx) -> None:
    group_id = ctx.group_id
    if group_id is None:
        return
    async with (
        game.locks.setdefault(group_id, asyncio.Lock()),
        session_scope() as session,
    ):
        data = await repo.game_over(session, group_id)
    if data is None:
        return
    await game.send_success(ctx, data)
    await ctx.send.text("迪拉熊帮大家揭晓答案啦~")


async def open_char(ctx: Ctx, raw: str) -> None:
    group_id = ctx.group_id
    if group_id is None:
        return
    async with (
        game.locks.setdefault(group_id, asyncio.Lock()),
        session_scope() as session,
    ):
        status, data = await repo.open_char(
            session, group_id, raw, ctx.user_id
        )
        if status is repo.OpenCharStatus.NOT_GAMING:
            return
        if status is repo.OpenCharStatus.EXIST:
            await game.send_sticker(ctx, "这个字已经开过了mai~换一个吧~")
            return
        if status is repo.OpenCharStatus.GROUP_LIMIT:
            await game.send_sticker(
                ctx, "大家已经开了很多个字了，试着猜猜是什么歌吧~"
            )
            return
        if status is repo.OpenCharStatus.USER_LIMIT:
            await game.send_sticker(
                ctx, "你已经开了很多个字了，试着猜猜是什么歌吧~"
            )
            return
        if data is None:
            return
        opened = game.new_opened(data)
        if opened:
            now = int(datetime.now(UTC).timestamp())
            await game.announce_correct(
                ctx, session, group_id, ctx.user_id, data, now, opened
            )
        fresh = await repo.build_data(session, group_id)
    await game.send_board(ctx, fresh)
    if game.is_game_over(fresh):
        async with session_scope() as session:
            await repo.game_over(session, group_id)
        await ctx.send.text("全部答对啦，恭喜mai~🎉")


async def _pick_target(
    ctx: Ctx,
    session: AsyncSession,
    group_id: int,
    index: int | None,
    field: str,
    limit: int,
) -> dict | None:
    data = await repo.get_data(session, group_id)
    if data is None:
        return None
    if index is not None:
        if index >= len(data["game_contents"]):
            await game.send_sticker(ctx, "没有这首歌哦，编号是 1-5 呢~")
            return None
        target = data["game_contents"][index]
    else:
        candidates = [
            item
            for item in data["game_contents"]
            if not item["is_correct"] and item[field] < limit
        ]
        if not candidates:
            await game.send_sticker(
                ctx, "已经提示了很多次了，试着猜猜是什么歌吧~"
            )
            return None
        target = candidates[int(np.random.default_rng().integers(len(candidates)))]
    if target["is_correct"]:
        await game.send_sticker(
            ctx, f"第{target['index']}首歌已经猜对了mai~"
        )
        return None
    if target[field] >= limit:
        await game.send_sticker(
            ctx,
            f"第{target['index']}首歌已经提示了很多次了，试着猜猜是什么歌吧~",
        )
        return None
    await repo.add_participant(
        session, group_id, target["index"], ctx.user_id
    )
    await repo.increment_counter(
        session, group_id, target["index"], field
    )
    return target


async def tip(ctx: Ctx, index: int | None) -> None:
    group_id = ctx.group_id
    if group_id is None:
        return
    async with game.locks.setdefault(group_id, asyncio.Lock()):  # noqa: SIM117
        async with session_scope() as session:
            data = await repo.get_data(session, group_id)
            if data is None:
                return
            song_list = await songs.fetch_song_list()
            if index is not None:
                if index >= len(data["game_contents"]):
                    await game.send_sticker(
                        ctx, "没有这首歌哦，编号是 1-5 呢~"
                    )
                    return
                target = data["game_contents"][index]
            else:
                candidates = [
                    item
                    for item in data["game_contents"]
                    if not item["is_correct"]
                    and all(key in item["tips"] for key in songs.TIP_KEYS)
                ]
                if not candidates:
                    await game.send_sticker(
                        ctx, "已经提示了很多次了，试着猜猜是什么歌吧~"
                    )
                    return
                rng = np.random.default_rng()
                target = candidates[int(rng.integers(len(candidates)))]

            if target["is_correct"]:
                await game.send_sticker(
                    ctx, f"第{target['index']}首歌已经猜对了mai~"
                )
                return
            keys = [key for key in songs.TIP_KEYS if key not in target["tips"]]
            if not keys:
                await game.send_sticker(
                    ctx,
                    f"第{target['index']}首歌已经提示了很多次了，"
                    "试着猜猜是什么歌吧~",
                )
                return
            matches = [
                song
                for song in song_list["songs"]
                if song["id"] == target["song_id"]
            ]
            if len(matches) != 1:
                await game.send_sticker(
                    ctx,
                    f"第{target['index']}首歌已经提示了很多次了，"
                    "试着猜猜是什么歌吧~",
                )
                return
            song = matches[0]
            key = keys[int(np.random.default_rng().integers(len(keys)))]
            await repo.add_participant(
                session, group_id, target["index"], ctx.user_id
            )
            await repo.add_tip(session, group_id, target["index"], key)
            length = None
            if key == "时长":
                try:
                    audio = await songs.fetch_music(target["song_id"])
                    length = songs.audio_length(audio)
                except Exception:
                    length = 0
    value = songs.tip_value(key, song, song_list, length)
    await ctx.send.text(f"第{target['index']}首歌的{key}是{value}mai~")


async def cover(ctx: Ctx, index: int | None) -> None:
    group_id = ctx.group_id
    if group_id is None:
        return
    async with game.locks.setdefault(group_id, asyncio.Lock()):  # noqa: SIM117
        async with session_scope() as session:
            target = await _pick_target(
                ctx, session, group_id, index, "pic_times", 2
            )
    if target is None:
        return
    try:
        raw_cover = await songs.fetch_jacket(target["song_id"])
    except Exception:
        await game.send_sticker(ctx, "封面跑丢了，稍后再试试吧~")
        return
    rng = np.random.default_rng()
    cropped, geometry = await asyncio.to_thread(
        songs.cover_crop, raw_cover, rng
    )
    data = {
        "index": target["index"],
        "jacketUrl": songs.jacket_url(target["song_id"]),
        "crop": {
            "x": geometry["x"],
            "y": geometry["y"],
            "w": geometry["width"],
            "h": geometry["height"],
        },
    }
    try:
        rendered = await render_client.render(
            "cover-crop", data, scene=ctx.scene
        )
        image = await inline_image(rendered.content, "封面提示")
    except Exception:
        try:
            image = await inline_image(cropped, "封面提示")
        except Exception:
            await ctx.send.send_image(cropped)
            return
    await ctx.send.send(
        markdown=f"第{target['index']}首歌的部分封面是——\r\n{image}"
    )


async def music(ctx: Ctx, index: int | None) -> None:
    group_id = ctx.group_id
    if group_id is None:
        return
    async with game.locks.setdefault(group_id, asyncio.Lock()):  # noqa: SIM117
        async with session_scope() as session:
            target = await _pick_target(
                ctx, session, group_id, index, "aud_times", 1
            )
    if target is None:
        return
    try:
        audio = await songs.fetch_music(target["song_id"])
        clip_duration = min(1000, len(audio))
        max_start = max(0, len(audio) - clip_duration)
        rng = np.random.default_rng()
        position = (
            int(rng.integers(0, max_start, endpoint=True))
            if max_start
            else 0
        )
        clip = audio[position : position + clip_duration]
        payload = await asyncio.to_thread(songs.render_audio_clip, clip)
    except Exception:
        await game.send_sticker(ctx, "音频跑丢了，稍后再试试吧~")
        return
    minutes, seconds = divmod(position // 1000, 60)
    await ctx.send.text(
        f"第{target['index']}首歌的{minutes}:{seconds:02d}是——"
    )
    await game.send_audio(payload)


async def _early_rule(event: Event) -> bool:
    return bool(event.get_plaintext().strip())


_guesses = on_message(rule=_early_rule, priority=2**9, block=False)


@_guesses.handle()
async def _on_guess(bot: Bot, event: Event, session: Uninfo) -> None:
    text = event.get_plaintext().strip()
    ctx = await commands.build_ctx(bot, session, event)
    group_id = ctx.group_id
    if group_id is None:
        return
    async with game.locks.setdefault(group_id, asyncio.Lock()):  # noqa: SIM117
        async with session_scope() as db:
            data = await repo.get_data(db, group_id)
            if data is None:
                return
            song_ids = await game.find_song_ids(db, text)
            if not song_ids:
                return
            guesses = game.guess_success(data, song_ids)
            if not guesses:
                return
            now = int(datetime.now(UTC).timestamp())
            await game.announce_correct(
                ctx, db, group_id, ctx.user_id, data, now, guesses
            )
            await behavior.log_behavior(
                db, ctx.user_id, "wordle", "guessing", text
            )
            fresh = await repo.build_data(db, group_id)
    await game.send_board(ctx, fresh)
    if game.is_game_over(fresh):
        async with session_scope() as db:
            await repo.game_over(db, group_id)
        await ctx.send.text("全部答对啦，恭喜mai~🎉")


async def _log(ctx: Ctx, subcommand: str) -> None:
    async with session_scope() as db:
        await behavior.log_behavior(db, ctx.user_id, "wordle", subcommand, "")


@actions.action(PAGE, "start")
async def _start_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _log(ctx, "game_start")
    await start_game(ctx)


@actions.action(PAGE, "end")
async def _end_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _log(ctx, "pass_game")
    await end_game(ctx)


@actions.action(PAGE, "tip")
async def _tip_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _log(ctx, "info_tip")
    await tip(ctx, None)


@actions.action(PAGE, "cover")
async def _cover_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _log(ctx, "pic_tip")
    await cover(ctx, None)


@actions.action(PAGE, "music")
async def _music_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _log(ctx, "aud_tip")
    await music(ctx, None)


@actions.action(PAGE, "rank")
async def _rank_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _log(ctx, "rank")
    await send_rank(ctx)


@actions.action(PAGE, "rankth")
async def _rankth_button(ctx, payload) -> None:  # type: ignore[no-untyped-def]
    await _log(ctx, "rankth")
    await send_rankth(ctx)


_group_leave = on_notice(
    rule=lambda event: isinstance(event, GroupDelRobotEvent),
    priority=1,
    block=False,
)


@_group_leave.handle()
async def _on_group_leave(event: GroupDelRobotEvent) -> None:
    if not isinstance(event, GroupDelRobotEvent):
        return
    async with session_scope() as db:
        group = await resolve_group(db, event.group_openid)
        group_id = group.id
    game.locks.pop(group_id, None)
