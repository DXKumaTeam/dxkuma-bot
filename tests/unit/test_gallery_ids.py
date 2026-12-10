from __future__ import annotations

import re
from datetime import datetime, timedelta

from dxkuma_bot.adapters.nonebot.features.gallery_picture import helpers


def test_item_id_is_content_hash() -> None:
    first = helpers.item_id(b"same-bytes")
    assert first == helpers.item_id(b"same-bytes")
    assert re.fullmatch(r"[0-9a-f]{8}", first)


def test_item_id_changes_with_content() -> None:
    assert helpers.item_id(b"one") != helpers.item_id(b"two")


def test_picture_text_accepts_aliases_and_prefixes() -> None:
    assert helpers.picture_text_ok("随机迪拉熊")
    assert helpers.picture_text_ok("迪拉熊色图")
    assert helpers.picture_text_ok("dlx涩图")
    assert helpers.picture_text_ok("/随机dlxst")
    assert helpers.picture_text_ok("迪拉熊")


def test_picture_text_rejects_unrelated() -> None:
    assert not helpers.picture_text_ok("色图")
    assert not helpers.picture_text_ok("随机迪拉熊视频")
    assert not helpers.picture_text_ok("/")


def test_video_text() -> None:
    assert helpers.video_text_ok("随机迪拉熊视频")
    assert helpers.video_text_ok("dlx视频")
    assert not helpers.video_text_ok("随机迪拉熊色图")


def test_pinyin_gate_is_pronunciation() -> None:
    assert helpers.pinyin_matches("随机迪拉熊色图", helpers.PICTURE_PINYIN)
    assert helpers.pinyin_matches("迪拉熊涩图", helpers.PICTURE_PINYIN)
    assert not helpers.pinyin_matches("迪拉熊视频", helpers.PICTURE_PINYIN)


def test_rate_limit_window() -> None:
    groups: dict[str, list[datetime]] = {}
    start = datetime(2026, 1, 1, 12, 0, 0)
    for index in range(7):
        current = start + timedelta(seconds=10 * index)
        group = helpers.hit_rate_limit(groups, "g", current)
    assert len(group) == 7
    later = start + timedelta(minutes=3)
    group = helpers.hit_rate_limit(groups, "g", later)
    assert len(group) == 1


def test_week_key_format() -> None:
    assert re.fullmatch(r"\d{6}", helpers.week_key())
