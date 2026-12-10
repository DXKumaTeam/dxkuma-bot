from __future__ import annotations

from fractions import Fraction

import pytest

from dxkuma_bot.adapters.nonebot.features.wordle.parse import (
    board_lines,
    find_matching_song_ids,
    format_percent,
    mask_title,
    parse_open_char,
    parse_tip_index,
    title_all_opened,
)


def readings(char: str) -> tuple[str, ...]:
    return ()


def test_parse_open_char_accepts_single_char_and_letters() -> None:
    assert parse_open_char("你") == "你"
    assert parse_open_char(" A ") == "A"
    assert parse_open_char("abc") == "abc"


def test_parse_open_char_rejects_empty_or_long_cjk() -> None:
    with pytest.raises(ValueError):
        parse_open_char("")
    with pytest.raises(ValueError):
        parse_open_char("你好")


def test_parse_tip_index() -> None:
    assert parse_tip_index(None) is None
    assert parse_tip_index("1") == 0
    assert parse_tip_index(" 5 ") == 4
    assert parse_tip_index("9") is None


def test_find_matching_song_ids_by_title_id_and_dx_id() -> None:
    songs = [
        {
            "id": 123,
            "title": "PANDORA PARADOXXX",
            "difficulties": {"dx": [{"level": "15"}]},
        },
        {"id": 456, "title": "Other", "difficulties": {"dx": []}},
    ]
    assert find_matching_song_ids("pandora paradoXXX", songs) == [123]
    assert find_matching_song_ids("123", songs) == [123]
    assert find_matching_song_ids("10123", songs) == [123]
    assert find_matching_song_ids("456", songs) == [456]
    assert find_matching_song_ids("10123", [songs[1]]) == []


def test_mask_title_uses_shape_symbols() -> None:
    assert mask_title("A你1?", [], readings) == "□◎□◇"
    assert mask_title("A你", ["a"], readings) == "A◎"


def test_title_all_opened() -> None:
    assert title_all_opened("A你", ["a"], readings)
    assert not title_all_opened("A你", ["a", "你"], readings) is False
    assert title_all_opened("A 你", ["a", "你"], readings)


def test_board_lines_marks_fully_opened_titles_correct() -> None:
    game = {
        "opened_chars": ["a"],
        "game_contents": [
            {"index": 1, "title": "A", "is_correct": False},
            {"index": 2, "title": "AB", "is_correct": False},
            {"index": 3, "title": "C", "is_correct": True},
        ],
    }
    assert board_lines(game, readings) == ["✓ 1. A", "？2. A□", "✓ 3. C"]


def test_format_percent_truncates() -> None:
    assert format_percent(Fraction(1, 3), 4) == "33.3333%"
    assert format_percent(Fraction(1, 1), 2) == "100.00%"
