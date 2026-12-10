"""Validate bot-built payloads against the renderer's authoritative openapi.yaml.

The renderer repo is checked out by CI with `RENDER_FIXTURES` pointing at its
`fixtures/` directory; locally the tests skip unless the variable is set.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator

from dxkuma_bot.adapters.http import maimai_data

FIXTURES = Path(os.environ.get("RENDER_FIXTURES", ""))
pytestmark = pytest.mark.skipif(
    not (FIXTURES.is_dir() and (FIXTURES.parent / "openapi.yaml").is_file()),
    reason="renderer fixtures not checked out",
)


def _validator(name: str) -> Validator:
    text = (FIXTURES.parent / "openapi.yaml").read_text("utf-8")
    spec = yaml.safe_load(text)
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
        maimai_data.record_sheet_data(
            song, 0, stats, [_normalized()], utage=False
        )
    )


@pytest.mark.xfail(
    strict=False,
    reason="openapi 仍把 RecordCardData.extraInfo 声明为 integer；模板按小数展示",
)
def test_extra_info_decimal_until_schema_widened() -> None:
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
