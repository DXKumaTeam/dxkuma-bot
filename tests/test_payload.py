from __future__ import annotations

import time

import pytest

from dxkuma_bot.application.payload import (
    ExpiredPayload,
    InvalidPayload,
    Payload,
    parse_action_id,
)

KEY = "test-key"


def test_roundtrip() -> None:
    payload = Payload.create(
        scene="group", menu="bests", action="run", uid=42, args={"tag": "b50"}
    )
    decoded = Payload.decode(payload.encode(KEY), KEY)
    assert decoded.uid == 42
    assert decoded.args == {"tag": "b50"}
    assert decoded.action_id == "menu:bests:run"
    assert parse_action_id(decoded.action_id) == ("bests", "run")


def test_tamper_detected() -> None:
    token = Payload.create(scene="group", menu="m", action="a", uid=1).encode(KEY)
    body, sig = token.split(".", 1)
    forged_body = body[:-2] if body[-2] != "A" else body[:-2] + "AA"
    with pytest.raises(InvalidPayload):
        Payload.decode(f"{forged_body}.{sig}", KEY)


def test_wrong_key_rejected() -> None:
    token = Payload.create(scene="c2c", menu="m", action="a", uid=1).encode(KEY)
    with pytest.raises(InvalidPayload):
        Payload.decode(token, "other")


def test_expiry() -> None:
    payload = Payload(
        scene="c2c", menu="m", action="a", uid=1, exp=int(time.time()) - 1
    )
    with pytest.raises(ExpiredPayload):
        Payload.decode(payload.encode(KEY), KEY)
