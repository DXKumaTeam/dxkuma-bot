from __future__ import annotations

from dxkuma_bot.adapters.http import maimai_data
from dxkuma_bot.adapters.nonebot.features import bests
from dxkuma_bot.adapters.nonebot.features import list as list_feature
from dxkuma_bot.adapters.nonebot.features.music import (
    ALIAS_WHAT_ENTRY,
    CHARTWHAT_ENTRY,
    _parse_achv_qualifier,
    _parse_randsong_level,
)
from dxkuma_bot.application.registry import registry


def parse(entry, text: str) -> dict[str, str] | None:
    return registry.parse_body(entry, text)


def test_bests_aliases_and_case() -> None:
    assert parse(bests.BEST50_ENTRY, "b50") == {}
    assert parse(bests.BEST50_ENTRY, "50") == {}
    assert parse(bests.BEST50_ENTRY, "B50") == {}
    assert parse(bests.BEST50_ENTRY, "b50 12") is None
    assert parse(bests.ANI50_ENTRY, "an") == {}
    assert parse(bests.ANI50_ENTRY, "ani50") == {}
    assert parse(bests.FIT50_ENTRY, "fi50") == {}
    assert parse(bests.DXS50_ENTRY, "s50") == {}
    assert parse(bests.SD50_ENTRY, "fd50") == {}
    assert parse(bests.ALL50_ENTRY, "b") == {}
    assert parse(bests.SUNN50_ENTRY, "寸50") == {}
    assert parse(bests.LOCK50_ENTRY, "🔒") == {}


def test_star_and_rank_params() -> None:
    assert parse(bests.STAR50_ENTRY, "xx50012") == {"dx_star_count": "012"}
    assert parse(bests.STAR50_ENTRY, "x50 12") == {"dx_star_count": "12"}
    assert parse(bests.STAR50_ENTRY, "xx50") is None
    assert parse(bests.STAR50_ENTRY, "xx5016") is None

    assert parse(bests.RANK50_ENTRY, "ra50a") == {"rate_rules": "a"}
    assert parse(bests.RANK50_ENTRY, "r50 sss+") == {"rate_rules": "sss+"}
    assert parse(bests.RANK50_ENTRY, "ra50") is None


def test_rate_rule_normalisation() -> None:
    assert bests._parse_rate_rules("ss+a") == ["ssp", "a"]
    assert bests._parse_rate_rules("SSP+ C") == ["ssp", "c"]


def test_rr_rating_only_after_literal_50() -> None:
    assert parse(bests.RR50_ENTRY, "rr") == {}
    assert parse(bests.RR50_ENTRY, "rr50") == {"rating": "50"}
    assert parse(bests.RR50_ENTRY, "rr50 100") == {"rating": "50 100"}
    assert parse(bests.RR50_ENTRY, "ll 100") == {"rating": "100"}
    assert bests._parse_rr_rating("50 100") == "100"
    assert bests._parse_rr_rating("50") is None
    assert bests._parse_rr_rating("100") is None


def test_list_full_params() -> None:
    assert parse(list_feature.COMPLIST_ENTRY, "list13") == {"level": "13"}
    assert parse(list_feature.COMPLIST_ENTRY, "list 13+ 2") == {
        "level": "13+",
        "page": "2",
    }
    assert parse(list_feature.COMPLIST_ENTRY, "成绩表 彩") == {"level": "彩"}
    assert parse(list_feature.COMPLIST_ENTRY, "list") is None


def test_list_star_and_rank_page() -> None:
    assert parse(list_feature.STARLIST_ENTRY, "xx表012") == {
        "dx_star_count": "012"
    }
    assert parse(list_feature.STARLIST_ENTRY, "xx表012 3") == {
        "dx_star_count": "012",
        "page": "3",
    }
    assert parse(list_feature.STARLIST_ENTRY, "xx表") is None
    assert parse(list_feature.RANKLIST_ENTRY, "ra表sss 2") == {
        "rate_rules": "sss",
        "page": "2",
    }
    assert parse(list_feature.FCLIST_ENTRY, "fc列表 3") == {"page": "3"}


def test_music_level_and_qualifier_parsing() -> None:
    assert _parse_randsong_level("紫12") == (3, "12", "level")
    assert _parse_randsong_level("13.5") == (None, 13.5, "ds")
    assert _parse_randsong_level("白13+")[0] == 4

    assert _parse_achv_qualifier("紫dx") == (3, True, False, "dx")
    assert _parse_achv_qualifier("2p") == (1, False, True, "宴")
    assert _parse_achv_qualifier("左") == (0, False, True, "宴")


def test_combo_sync_renderer_index() -> None:
    assert [maimai_data.combo_bits(v) for v in ("fc", "fcp", "ap", "app")] == [
        1,
        2,
        3,
        4,
    ]
    assert [maimai_data.combo_bits(v) for v in (2, 3, 4, 5)] == [1, 2, 3, 4]
    assert [maimai_data.sync_bits(v) for v in ("sync", "fs", "fsp", "fsd", "fsdp")] == [
        1,
        2,
        3,
        4,
        5,
    ]
    assert [maimai_data.sync_bits(v) for v in (1, 3, 7, 11, 15)] == [1, 2, 3, 4, 5]


def test_normalize_record_uses_renderer_indexes() -> None:
    record = maimai_data.normalize_record(
        {
            "songId": 1234,
            "songType": 2,
            "difficulty": 3,
            "achievements": 100.5,
            "rank": "sssp",
            "comboFlag": "app",
            "syncFlag": "fsdp",
        }
    )
    assert record is not None
    assert (record["combo"], record["sync"]) == (4, 5)
    card = maimai_data.record_card(record, [], 1)
    assert (card["comboFlag"], card["syncFlag"]) == (4, 5)


def test_tail_intents_with_optional_leading_param() -> None:
    assert registry.intent_matches(CHARTWHAT_ENTRY, "千本桜 是什么歌")
    assert registry.intent_matches(ALIAS_WHAT_ENTRY, "千本桜有什么别名")
    assert not registry.intent_matches(CHARTWHAT_ENTRY, "随便聊聊")
    assert parse(CHARTWHAT_ENTRY, "千本桜 是什么歌") == {
        "song": "千本桜",
        "tail": "是什么歌",
    }
