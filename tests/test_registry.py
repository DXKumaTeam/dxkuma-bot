from __future__ import annotations

import pytest

from dxkuma_bot.application.registry import (
    MAX_BUTTONS,
    Button,
    Entry,
    MenuPage,
    Param,
    Registry,
    RegistryError,
    Scene,
)

PREFIX = "dlx"


def make_registry() -> Registry:
    reg = Registry()
    reg.entry(
        Entry(
            id="bests",
            title="B50",
            aliases=(r"b50",),
            params=(Param("star", r"[0-9]{1,2}", required=False),),
            panel=True,
        )
    )
    reg.entry(Entry(id="rank", title="厨力榜", aliases=(r"rank",)))
    reg.entry(
        Entry(
            id="xx",
            title="XX50",
            aliases=(r"xx50",),
            params=(Param("star", r"[0-9]{1,2}"),),
        )
    )
    return reg


def _intent(reg: Registry, text: str) -> Entry:
    entry = reg.find_intent(text, prefix=PREFIX)
    assert entry is not None
    return entry


def test_fullmatch_for_paramless() -> None:
    reg = make_registry()
    assert _intent(reg, "dlx rank").id == "rank"
    assert reg.find_intent("dlx rank 2", prefix=PREFIX) is None


def test_alias_needs_param_boundary() -> None:
    reg = make_registry()
    assert _intent(reg, "dlx rank").id == "rank"
    assert _intent(reg, "dlx b50").id == "bests"
    assert _intent(reg, "dlx b50 12").id == "bests"


def test_parse() -> None:
    reg = make_registry()
    entry = reg.entry_by_id("xx")
    assert entry is not None
    assert reg.parse(entry, "dlx xx50 13", prefix=PREFIX) == {"star": "13"}
    assert reg.parse(entry, "dlx xx50", prefix=PREFIX) is None


def test_page_button_cap() -> None:
    reg = Registry()
    buttons = tuple(
        Button(action=f"a{i}", label=str(i)) for i in range(MAX_BUTTONS + 1)
    )
    with pytest.raises(RegistryError):
        reg.page(MenuPage(id="p", title="p", buttons=buttons))


def test_scene_filtering() -> None:
    reg = Registry()
    reg.page(MenuPage(id="g", title="g", scenes=frozenset({Scene.GROUP})))
    assert [p.id for p in reg.pages_for(Scene.GROUP)] == ["g"]
    assert reg.pages_for(Scene.C2C) == []
