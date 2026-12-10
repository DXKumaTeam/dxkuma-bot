"""猜歌局公共流程：盘面、猜中兑现、排行榜文案。"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path

from nonebot_plugin_alconna import UniMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dxkuma_bot.adapters.db.models import Identity
from dxkuma_bot.adapters.db.repo import PLATFORM
from dxkuma_bot.adapters.http.renderer import render_client
from dxkuma_bot.adapters.nonebot.ctx import Ctx
from dxkuma_bot.adapters.nonebot.send import (
    escape_markdown,
    inline_image,
    link_button,
)

from . import ranking, repo, songs, stars
from .parse import (
    board_lines,
    find_matching_song_ids,
    success_lines,
    title_all_opened,
)

STICKER_DIR = Path("resources/reactions")

locks: dict[int, asyncio.Lock] = {}


async def send_sticker(ctx: Ctx, text: str, name: str = "struggle.png") -> None:
    path = STICKER_DIR / name
    if path.is_file():
        await ctx.send.send(text=text, image=path)
    else:
        await ctx.send.text(text)


async def find_song_ids(session: AsyncSession, name: str) -> list[int]:
    song_list = await songs.fetch_song_list()
    matched = find_matching_song_ids(name, song_list["songs"])
    if matched:
        return matched
    return await songs.fuzzy_aliases(session, name)


def new_opened(game_data: dict) -> list[tuple[int, str, int]]:
    found: list[tuple[int, str, int]] = []
    for content in game_data["game_contents"]:
        if content["is_correct"]:
            continue
        if title_all_opened(
            content["title"], game_data["opened_chars"], songs.readings
        ):
            found.append(
                (content["index"], content["title"], content["song_id"])
            )
    return found


def guess_success(
    game_data: dict, song_ids: list[int]
) -> list[tuple[int, str, int]]:
    return [
        (content["index"], content["title"], content["song_id"])
        for content in game_data["game_contents"]
        if not content["is_correct"] and content["song_id"] in song_ids
    ]


def is_game_over(game_data: dict) -> bool:
    return all(
        content["is_correct"] for content in game_data["game_contents"]
    )


async def calculate_ranking(
    session: AsyncSession,
    owner_id: int,
    game_data: dict,
    index: int,
    when: int,
) -> None:
    content = next(
        item for item in game_data["game_contents"] if item["index"] == index
    )
    await ranking.wordle_ranking.add_score(
        session,
        owner_id,
        content["opc_times"],
        len(content["tips"]),
        content["pic_times"],
        content["aud_times"],
        True,
    )
    from .times import wordle_times

    await wordle_times.add(session, owner_id, when)
    for player_id in content["parts"]:
        if player_id == owner_id:
            continue
        await ranking.wordle_ranking.add_score(
            session,
            player_id,
            content["opc_times"],
            len(content["tips"]),
            content["pic_times"],
            content["aud_times"],
            False,
        )
        await wordle_times.add(session, player_id, when)


async def announce_correct(
    ctx: Ctx,
    session: AsyncSession,
    group_id: int,
    owner_id: int,
    game_data: dict,
    when: int,
    guesses: list[tuple[int, str, int]],
) -> None:
    for index, title, song_id in guesses:
        await repo.mark_correct(session, group_id, index)
        await calculate_ranking(session, owner_id, game_data, index, when)
        star, method, extend, reward = await stars.give_rewards(
            session, owner_id, 15, 35, "开字母猜中歌曲", when
        )

        res_id = song_id % 10000
        page_url = (
            f"https://maimai.lxns.net/songs?game=maimai&song_id={res_id}"
        )
        lines = [f"猜对啦~🎉第{index}首歌是——", escape_markdown(title)]
        try:
            cover = await songs.fetch_jacket(song_id)
            lines.append(await inline_image(cover, "封面"))
        except Exception:
            pass
        await ctx.send.send(
            markdown="\r\n".join(lines),
            keyboard_rows=[[link_button("查看乐曲信息", page_url)]],
        )

        message = f"迪拉熊奖励你{star}颗★mai~"
        match method & 0b1111:
            case 0b0010:
                message += "ALL PERFECT＋！"
            case 0b0011:
                message += f"人品大爆发，迪拉熊额外给你{extend}颗★哦~"
        if method & 0b0001_0000:
            message += f"今日首次奖励，迪拉熊额外给你{reward}颗★哦~"
        await ctx.send.text(message)


def board_data(game_data: dict) -> dict:
    lines = board_lines(game_data, songs.readings)
    contents = []
    for content, line in zip(
        game_data["game_contents"], lines, strict=True
    ):
        contents.append(
            {
                "index": content["index"],
                "titleMasked": line,
                "isCorrect": content["is_correct"],
            }
        )
    return {
        "openedChars": [
            {"char": char} for char in game_data["opened_chars"]
        ],
        "used": {
            "pic": sum(
                item["pic_times"] for item in game_data["game_contents"]
            ),
            "aud": sum(
                item["aud_times"] for item in game_data["game_contents"]
            ),
            "opc": sum(
                item["opc_times"] for item in game_data["game_contents"]
            ),
        },
        "contents": contents,
        "opened": game_data["opened_chars"],
        "rows": [
            {
                "index": content["index"],
                "display": line,
                "opened": not line.startswith("？"),
                "correct": content["is_correct"],
                "tips": len(content["tips"]),
                "pictures": content["pic_times"],
                "audio": content["aud_times"],
                "characters": content["opc_times"],
            }
            for content, line in zip(
                game_data["game_contents"], lines, strict=True
            )
        ],
        "timezone": "UTC+4",
    }


async def send_board(ctx: Ctx, game_data: dict) -> None:
    lines = board_lines(game_data, songs.readings)
    text = escape_markdown("\r\n".join(lines))
    try:
        rendered = await render_client.render(
            "wordle-board", board_data(game_data), scene=ctx.scene
        )
        image = await inline_image(rendered.content, "猜歌盘面")
    except Exception:
        await ctx.send.send(markdown=text)
        return
    await ctx.send.send(markdown=image + "\r\n\r\n" + text)


async def send_success(ctx: Ctx, game_data: dict) -> None:
    await ctx.send.send(
        markdown=escape_markdown("\r\n".join(success_lines(game_data)))
    )


def _mask(value: str) -> str:
    if len(value) > 8:
        return f"{value[:4]}…{value[-4:]}"
    return value


async def display_names(
    session: AsyncSession, owner_ids: list[int]
) -> dict[int, str]:
    if not owner_ids:
        return {}
    rows = await session.execute(
        select(Identity.user_id, Identity.external_id).where(
            Identity.user_id.in_(owner_ids),
            Identity.platform == PLATFORM,
        )
    )
    names: dict[int, str] = {}
    for owner_id, external in rows:
        names.setdefault(owner_id, _mask(external))
    return {owner_id: names.get(owner_id, "神秘人") for owner_id in owner_ids}


def local_time(when: int) -> str:
    return (
        datetime.fromtimestamp(when, UTC)
        .astimezone()
        .strftime("%Y-%m-%d %H:%M")
    )


async def send_audio(raw: bytes) -> None:
    await UniMessage.voice(raw=raw).send()
