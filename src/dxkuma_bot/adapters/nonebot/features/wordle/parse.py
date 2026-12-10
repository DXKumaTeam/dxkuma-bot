"""猜歌的纯解析/盘面规则，便于单测且不依赖 nonebot 运行时。"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable
from fractions import Fraction

OPEN_CHAR_RE = re.compile(r"(?:[a-zA-Z]{1,16}|[^\r\n])")
TIP_INDEX_RE = re.compile(r"[1-5]")

Readings = Callable[[str], Iterable[str]]


def parse_open_char(raw: str) -> str:
    text = raw.strip()
    if not OPEN_CHAR_RE.fullmatch(text):
        raise ValueError("invalid open char")
    return text


def parse_tip_index(raw: str | None) -> int | None:
    if raw is None:
        return None
    text = raw.strip()
    if not TIP_INDEX_RE.fullmatch(text):
        return None
    return int(text) - 1


def is_char_opened(
    char: str, opened: Iterable[str], readings: Readings
) -> bool:
    if char == " " or not char.isprintable():
        return True
    opened_set = set(opened)
    if char.casefold() in opened_set:
        return True
    return any(
        value.casefold() in opened_set for value in readings(char)
    )


def title_all_opened(
    title: str, opened: Iterable[str], readings: Readings
) -> bool:
    opened_set = set(opened)
    return all(
        is_char_opened(char, opened_set, readings) for char in title
    )


def mask_title(title: str, opened: Iterable[str], readings: Readings) -> str:
    opened_set = set(opened)
    result = []
    for char in title:
        if is_char_opened(char, opened_set, readings):
            result.append(char)
            continue
        name = unicodedata.name(char, "").casefold()
        if ("latin" in name and "letter" in name) or "digit" in name:
            result.append("□")
        elif (
            "cjk" in name
            or "hiragana letter" in name
            or "katakana letter" in name
        ):
            result.append("◎")
        else:
            result.append("◇")
    return "".join(result)


def find_matching_song_ids(name: str, songs: Iterable[dict]) -> list[int]:
    folded = name.casefold()
    matched: list[int] = []
    for song in songs:
        song_id = song["id"]
        if (
            folded == str(song.get("title", "")).casefold()
            or name == str(song_id)
            or (
                len(song.get("difficulties", {}).get("dx", [])) > 0
                and name == str(10000 + song_id)
            )
        ):
            matched.append(song_id)
    return matched


def board_lines(game_data: dict, readings: Readings) -> list[str]:
    opened = game_data["opened_chars"]
    lines: list[str] = []
    for content in game_data["game_contents"]:
        if content["is_correct"]:
            lines.append(f"✓ {content['index']}. {content['title']}")
            continue
        if title_all_opened(content["title"], opened, readings):
            lines.append(f"✓ {content['index']}. {content['title']}")
        else:
            display = mask_title(content["title"], opened, readings)
            lines.append(f"？{content['index']}. {display}")
    return lines


def success_lines(game_data: dict) -> list[str]:
    return [
        f"{'✓' if content['is_correct'] else '✕'} {content['index']}. "
        f"{content['title']}"
        for content in game_data["game_contents"]
    ]


def format_fraction(value: float | Fraction, digits: int) -> str:
    frac = value if isinstance(value, Fraction) else Fraction(str(value))
    scale = 10**digits
    scaled = abs(frac) * scale
    scaled_value = scaled.numerator // scaled.denominator
    sign = "-" if frac < 0 else ""
    numerator, denominator = divmod(scaled_value, scale)
    return f"{sign}{numerator}.{denominator:0{digits}d}"


def format_percent(value: float | Fraction, digits: int) -> str:
    frac = value if isinstance(value, Fraction) else Fraction(str(value))
    return f"{format_fraction(frac * 100, digits)}%"
