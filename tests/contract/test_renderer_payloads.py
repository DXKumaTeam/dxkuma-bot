"""Nine not-yet-openapi'd payloads are held to the provisional schemas.

The schemas in docs/contracts/renderer-schemas.yaml are proposals for the
renderer's openapi.yaml; once they land there, this file moves to the
fixture-driven checks in test_schema_fixtures.py.
"""

from __future__ import annotations

from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

import orjson
import pytest
import yaml
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator

from dxkuma_bot.adapters.nonebot.features import check as check_feature
from dxkuma_bot.adapters.nonebot.features import gallery_picture, settings, wordle
from dxkuma_bot.adapters.nonebot.features import uptime as uptime_feature
from dxkuma_bot.adapters.nonebot.features.queue import panel
from dxkuma_bot.adapters.nonebot.features.wordle import game, rank
from dxkuma_bot.application import menus

SCHEMAS = yaml.safe_load(
    (
        Path(__file__).parents[2] / "docs" / "contracts" / "renderer-schemas.yaml"
    ).read_text("utf-8")
)["components"]["schemas"]


def _validator(name: str) -> Validator:
    return Draft202012Validator(
        {"components": {"schemas": SCHEMAS}, "$ref": f"#/components/schemas/{name}"}
    )


def _wire(data: dict) -> dict:
    return orjson.loads(orjson.dumps(data))


def test_menu_poster_data() -> None:
    assert _validator("MenuPosterData").is_valid(
        _wire(menus.poster_data("主菜单", "group"))
    )


def test_setting_picker_data() -> None:
    items = [{"id": "1", "name": "框", "url": "https://example.com/1.png"}]
    assert _validator("SettingPickerData").is_valid(
        _wire(settings.picker_data("plate", "1", items))
    )


def test_gallery_caption_data() -> None:
    assert _validator("GalleryCaptionData").is_valid(
        _wire(
            gallery_picture.caption_data("abc", 3, "https://example.com/a.png", False)
        )
    )


def test_queue_panel_data() -> None:
    assert _validator("QueuePanelData").is_valid(_wire(panel.panel_data([_arcade()])))


def _arcade() -> dict:
    return {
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


def test_wordle_board_data() -> None:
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
    assert _validator("WordleBoardData").is_valid(_wire(game.board_data(game_data)))


def test_wordle_rank_data() -> None:
    data = rank._chart_data([(1, Fraction(1, 2), 3)], {1: "人"}, Fraction(1, 3))
    assert _validator("WordleRankData").is_valid(_wire(data))


def test_check_report_data() -> None:
    flagged = [
        {
            "title": "テスト",
            "id": "1234",
            "diff": "MASTER",
            "ra": 300,
            "achievements": 100.5,
        }
    ]
    assert _validator("CheckReportData").is_valid(
        _wire(check_feature._report_data(10, flagged, 2.0))
    )


def test_uptime_chart_data() -> None:
    data = uptime_feature._chart_data({"svc": [(1, 20.0)]}, "在线", True)
    assert _validator("UptimeChartData").is_valid(_wire(data))


def test_cover_crop_data() -> None:
    data = wordle.cover_data(
        1, "https://example.com/j.png", {"x": 1, "y": 2, "width": 3, "height": 4}
    )
    assert _validator("CoverCropData").is_valid(_wire(data))


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("SettingPickerData", {"kind": "plate", "selected": "1", "items": []}),
        ("WordleBoardData", {"openedChars": [], "used": {}, "contents": []}),
        ("CoverCropData", {"index": 1, "jacketUrl": "x", "crop": {"x": 0}}),
    ],
)
def test_required_fields_enforced(name: str, data: dict) -> None:
    assert not _validator(name).is_valid(data)
