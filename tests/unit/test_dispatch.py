from __future__ import annotations

from dxkuma_bot.application.commands import find_intent
from dxkuma_bot.application.registry import Entry, Param, Scene, registry


def _entry(entry_id: str, alias: str, *, bypass: bool = False, param: bool = False):
    if registry.entry_by_id(entry_id):
        return
    registry.entry(
        Entry(
            id=entry_id,
            title=entry_id,
            aliases=(alias,),
            params=(Param("p", r"\d+"),) if param else (),
            bypass_prefix=bypass,
            scenes=frozenset({Scene.GROUP, Scene.C2C}),
        )
    )


def test_prefix_required_by_default() -> None:
    _entry("t.rank", "trank")
    assert find_intent("trank", scene=Scene.GROUP) is None
    found = find_intent("dlx trank", scene=Scene.GROUP)
    assert found is not None
    assert found.id == "t.rank"


def test_bypass_allows_bare() -> None:
    _entry("t.about", "tabout", bypass=True)
    found = find_intent("tabout", scene=Scene.C2C)
    assert found and found.id == "t.about"


def test_to_me_allows_missing_prefix() -> None:
    _entry("t.b50", "tb50")
    found = find_intent("tb50", scene=Scene.GROUP, to_me=True)
    assert found and found.id == "t.b50"


def test_alias_boundary() -> None:
    _entry("t.xx", "txx", param=True)
    assert find_intent("dlx txx", scene=Scene.GROUP) is not None
    assert find_intent("dlx txx 12", scene=Scene.GROUP) is not None
    assert find_intent("dlx txxabc", scene=Scene.GROUP) is None
