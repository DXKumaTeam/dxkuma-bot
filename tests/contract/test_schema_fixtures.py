"""Validate bot-built payloads against the renderer's authoritative openapi.yaml.

The renderer repo is checked out by CI with `RENDER_FIXTURES` pointing at its
`fixtures/` directory; locally the tests skip unless the variable is set.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

import orjson
import pytest
import yaml
from jsonschema import Draft202012Validator, ValidationError
from jsonschema.protocols import Validator

from dxkuma_bot.adapters.http import maimai_data
from dxkuma_bot.adapters.nonebot.features import check as check_feature
from dxkuma_bot.adapters.nonebot.features import gallery_picture, settings, wordle
from dxkuma_bot.adapters.nonebot.features import uptime as uptime_feature
from dxkuma_bot.adapters.nonebot.features.queue import panel
from dxkuma_bot.adapters.nonebot.features.wordle import game, rank
from dxkuma_bot.application import menus

FIXTURES = Path(os.environ.get("RENDER_FIXTURES", ""))
pytestmark = pytest.mark.skipif(
    not (FIXTURES.is_dir() and (FIXTURES.parent / "openapi.yaml").is_file()),
    reason="renderer fixtures not checked out",
)


def _validator(name: str) -> Validator:
    text = (FIXTURES.parent / "openapi.yaml").read_text("utf-8")
    spec = yaml.safe_load(text)
    if name not in spec["components"]["schemas"]:
        pytest.skip(f"openapi at the checked-out ref lacks {name}")
    return Draft202012Validator(
        {"components": spec["components"], "$ref": f"#/components/schemas/{name}"}
    )


def _normalized() -> dict:
    record = maimai_data.normalize_record(
        {
            "songId": 1234,
            "songType": 2,
            "difficulty": 4,
            "achievements": 100.5,
            "rank": "sssp",
            "comboFlag": "app",
            "syncFlag": "fsdp",
            "dxScore": 3000,
            "levelValue": 14.2,
            "title": "テスト",
            "level": "14+",
            "dxRating": 340,
        }
    )
    assert record is not None
    return record


def _user() -> dict:
    return maimai_data.page_user(
        {
            "name": "プレイヤー",
            "dxRating": 15000,
            "title": "テスト",
            "iconId": 1,
            "plateId": 1,
            "frameId": 1,
            "prober": "DivingFish",
        }
    )


def _song() -> dict:
    return {
        "id": 1234,
        "title": "テスト",
        "type": "DX",
        "basic_info": {"artist": "a", "bpm": 180, "genre": "流行", "from": "Ver.DX"},
        "ds": [14.2],
        "charts": [{"level": "14+", "charter": "charter", "notes": [1, 2, 3, 4, 5]}],
    }


def test_bests_page_data_matches_schema() -> None:
    record = _normalized()
    card = maimai_data.record_card(record, ["fit_level"], 1)
    data = {
        "user": _user(),
        "everRating": 340,
        "currentRating": 0,
        "everRecords": [card],
        "currentRecords": [],
        "tags": ["fit_level"],
        "version": "Ver.DX",
        "now": "2026/12/10 12:00+0800",
    }
    _validator("BestsPageData").validate(data)


def test_list_page_data_matches_schema() -> None:
    record = _normalized()
    data = {
        "user": _user(),
        "records": [maimai_data.record_card(record, ["level"], 1)],
        "pageNumber": 1,
        "totalPages": 1,
        "rankCounts": [0] * 7,
        "comboCounts": [0] * 7,
        "totalCount": 1,
        "startIndex": 0,
        "tags": ["level"],
        "version": "Ver.DX",
        "now": "2026/12/10 12:00+0800",
        "condition": "14+",
    }
    _validator("ListPageData").validate(data)


def test_sheet_payloads_match_schema() -> None:
    song = _song()
    stats: dict = {}
    _validator("ChartSheet").validate(
        maimai_data.chart_sheet_data(song, 0, stats, utage=False)
    )
    _validator("TheorySheet").validate(
        maimai_data.theory_sheet_data(song, 0, stats, utage=False)
    )
    _validator("RecordSheet").validate(
        maimai_data.record_sheet_data(song, 0, stats, [_normalized()], utage=False)
    )


def test_extra_info_decimal() -> None:
    card = maimai_data.record_card(_normalized(), ["std_dev"], 1)
    card["extraInfo"] = 0.63
    data = {
        "user": _user(),
        "records": [card],
        "pageNumber": 1,
        "totalPages": 1,
        "rankCounts": [0] * 7,
        "comboCounts": [0] * 7,
        "totalCount": 1,
        "startIndex": 0,
        "tags": ["std_dev"],
        "version": "Ver.DX",
        "now": "2026/12/10 12:00+0800",
        "condition": "",
    }
    _validator("ListPageData").validate(data)


def _wire(data: dict) -> dict:
    return orjson.loads(orjson.dumps(data))


def test_menu_poster() -> None:
    _validator("MenuPosterData").validate(_wire(menus.poster_data("主菜单", "group")))


def test_setting_picker() -> None:
    items = [{"id": "1", "name": "框", "url": "https://example.com/1.png"}]
    _validator("SettingPickerData").validate(
        _wire(settings.picker_data("plate", "1", items))
    )


def test_gallery_caption() -> None:
    _validator("GalleryCaptionData").validate(
        _wire(
            gallery_picture.caption_data("abc", 3, "https://example.com/a.png", False)
        )
    )


def test_gallery_caption_accepts_data_uri() -> None:
    thumb = "data:image/jpeg;base64," + "A" * 60_000
    data = _wire(gallery_picture.caption_data("abc", 3, thumb, False))
    try:
        _validator("GalleryCaptionData").validate(data)
    except ValidationError as exc:
        if "is too long" not in exc.message:
            raise
        pytest.xfail("openapi thumbnailUrl maxLength still rejects data URIs")


def test_queue_panel() -> None:
    arcade = {
        "name": "机厅",
        "count": 2,
        "action_times": 1,
        "aliases": ["j"],
        "last_action": {
            "time": datetime.now(UTC),
            "group": "群",
            "operator": "人",
            "before": 1,
        },
    }
    _validator("QueuePanelData").validate(_wire(panel.panel_data([arcade])))


def test_wordle_board() -> None:
    game_data = {
        "opened_chars": ["a"],
        "game_contents": [
            {
                "index": 1,
                "title": "テスト",
                "is_correct": False,
                "tips": [],
                "pic_times": 0,
                "aud_times": 0,
                "opc_times": 0,
            }
        ],
    }
    _validator("WordleBoardData").validate(_wire(game.board_data(game_data)))


def test_wordle_rank() -> None:
    data = rank._chart_data([(1, Fraction(1, 2), 3)], {1: "人"}, Fraction(1, 3))
    _validator("WordleRankData").validate(_wire(data))


def test_check_report() -> None:
    flagged = [
        {
            "title": "テスト",
            "id": "1234",
            "diff": "MASTER",
            "ra": 300,
            "achievements": 100.5,
        }
    ]
    _validator("CheckReportData").validate(
        _wire(check_feature._report_data(10, flagged, 2.0))
    )


def test_uptime_chart() -> None:
    _validator("UptimeChartData").validate(
        _wire(uptime_feature._chart_data({"svc": [(1, 20.0)]}, "在线", True))
    )


def test_cover_crop() -> None:
    data = wordle.cover_data(
        1, "https://example.com/j.png", {"x": 1, "y": 2, "width": 3, "height": 4}
    )
    _validator("CoverCropData").validate(_wire(data))
