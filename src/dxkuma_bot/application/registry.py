from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum

MAX_BUTTONS_PER_ROW = 5
MAX_ROWS = 5
MAX_BUTTONS = MAX_BUTTONS_PER_ROW * MAX_ROWS


class Scene(StrEnum):
    GROUP = "group"
    C2C = "c2c"


class ButtonKind(StrEnum):
    ACTION = "action"
    ENTER = "enter"
    LINK = "link"


@dataclass(frozen=True)
class Param:
    name: str
    pattern: str
    required: bool = True
    error: str = "格式好像不太对哦~"

    def regex(self) -> re.Pattern[str]:
        return re.compile(rf"(?:{self.pattern})\s*")


@dataclass(frozen=True)
class Button:
    action: str
    label: str
    kind: ButtonKind = ButtonKind.ACTION
    enter_text: str | None = None
    url: str | None = None
    admin: bool = False
    args: dict = field(default_factory=dict)
    style: int = 1
    mutex: str | None = None
    visited_label: str | None = None
    modal: str | None = None


@dataclass(frozen=True)
class MenuPage:
    id: str
    title: str
    parent: str | None = None
    order: int = 100
    buttons: tuple[Button, ...] = ()
    scenes: frozenset[Scene] = frozenset({Scene.GROUP, Scene.C2C})


@dataclass(frozen=True)
class Entry:
    id: str
    title: str
    aliases: tuple[str, ...]
    params: tuple[Param, ...] = ()
    scenes: frozenset[Scene] = frozenset({Scene.GROUP, Scene.C2C})
    bypass_prefix: bool = False
    admin: bool = False
    panel: bool = False
    panel_text: str = ""
    description: str = ""
    trailing_error: str = "命令后面这部分迪拉熊看不懂呢，要不要检查一下格式mai~"


class RegistryError(Exception):
    pass


class Registry:
    def __init__(self) -> None:
        self._entries: dict[str, Entry] = {}
        self._pages: dict[str, MenuPage] = {}

    def entry(self, entry: Entry) -> None:
        if entry.id in self._entries:
            raise RegistryError(f"duplicate entry {entry.id}")
        for param in entry.params:
            re.compile(param.pattern)
        self._entries[entry.id] = entry

    def page(self, page: MenuPage) -> None:
        if len(page.buttons) > MAX_BUTTONS:
            raise RegistryError(f"page {page.id} exceeds {MAX_BUTTONS} buttons")
        self._pages[page.id] = page

    def entries(self) -> list[Entry]:
        return list(self._entries.values())

    def entry_by_id(self, entry_id: str) -> Entry | None:
        return self._entries.get(entry_id)

    def page_by_id(self, page_id: str) -> MenuPage | None:
        return self._pages.get(page_id)

    def alias_rest(self, entry: Entry, body: str) -> str | None:
        best: re.Match[str] | None = None
        for alias in entry.aliases:
            match = re.match(rf"(?:{alias})", body)
            if match and (best is None or match.end() > best.end()):
                best = match
        return body[best.end() :] if best else None

    def intent_matches(self, entry: Entry, body: str) -> bool:
        return self._matches(entry, body, prefix="")

    def pages_for(self, scene: Scene) -> list[MenuPage]:
        return sorted(
            (p for p in self._pages.values() if scene in p.scenes and p.parent is None),
            key=lambda p: (p.order, p.id),
        )

    def find_intent(self, text: str, *, prefix: str) -> Entry | None:
        for entry in self._entries.values():
            if self._matches(entry, text, prefix=prefix):
                return entry
        return None

    def parse(self, entry: Entry, text: str, *, prefix: str) -> dict[str, str] | None:
        body = text.lstrip()
        if prefix and body.startswith(prefix):
            body = body[len(prefix) :].lstrip()
        return self.parse_body(entry, body)

    def parse_body(self, entry: Entry, body: str) -> dict[str, str] | None:
        rest = self.alias_rest(entry, body)
        if rest is None:
            return None
        rest = rest.lstrip()
        if not rest:
            if any(param.required for param in entry.params):
                return None
            return {}
        if not entry.params:
            return None
        values: dict[str, str] = {}
        pos = 0
        for param in entry.params:
            match = param.regex().match(rest, pos)
            if match is None:
                if param.required:
                    return None
                continue
            values[param.name] = match.group(0).strip()
            pos = match.end()
        if rest[pos:].strip():
            return None
        return values

    def _strip_alias(self, entry: Entry, text: str, *, prefix: str) -> str | None:
        body = text.lstrip()
        if body.startswith(prefix):
            body = body[len(prefix) :].lstrip()
        elif not entry.bypass_prefix:
            return None
        best: re.Match[str] | None = None
        for alias in entry.aliases:
            match = re.match(rf"(?:{alias})", body)
            if match and (best is None or match.end() > best.end()):
                best = match
        return body[best.end() :] if best else None

    def _matches(self, entry: Entry, text: str, *, prefix: str) -> bool:
        rest = self._strip_alias(entry, text, prefix=prefix)
        if rest is None:
            return False
        rest = rest.lstrip()
        if not rest:
            return True
        if not entry.params:
            return False
        pos = 0
        matched_any = False
        for param in entry.params:
            match = param.regex().match(rest, pos)
            if match is None:
                if param.required:
                    return False
                continue
            matched_any = True
            pos = match.end()
        return matched_any

    def pages_buttons_ok(self) -> None:
        for page in self._pages.values():
            if len(page.buttons) > MAX_BUTTONS:
                raise RegistryError(page.id)


registry = Registry()
