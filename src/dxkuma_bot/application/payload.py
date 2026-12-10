from __future__ import annotations

import base64
import hashlib
import hmac
import time
from dataclasses import dataclass, field

import orjson

VERSION = 1
TTL_SECONDS = 30 * 60

ACTION_SEP = ":"


class PayloadError(Exception):
    pass


class ExpiredPayload(PayloadError):
    pass


class InvalidPayload(PayloadError):
    pass


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _sign(body: bytes, key: str) -> str:
    return _b64e(hmac.new(key.encode(), body, hashlib.sha256).digest())


@dataclass(frozen=True)
class Payload:
    scene: str
    menu: str
    action: str
    args: dict = field(default_factory=dict)
    uid: int = 0
    exp: int = 0
    v: int = VERSION

    @classmethod
    def create(
        cls, *, scene: str, menu: str, action: str, uid: int, args=None, ttl=TTL_SECONDS
    ) -> Payload:
        return cls(
            scene=scene,
            menu=menu,
            action=action,
            args=args or {},
            uid=uid,
            exp=int(time.time()) + ttl,
        )

    @property
    def action_id(self) -> str:
        return ACTION_SEP.join(("menu", self.menu, self.action))

    def encode(self, key: str) -> str:
        body = orjson.dumps(
            {
                "v": self.v,
                "scene": self.scene,
                "menu": self.menu,
                "action": self.action,
                "args": self.args,
                "uid": self.uid,
                "exp": self.exp,
            }
        )
        return f"{_b64e(body)}.{_sign(body, key)}"

    @classmethod
    def decode(cls, token: str, key: str, *, now: int | None = None) -> Payload:
        try:
            body_b64, sig = token.split(".", 1)
            body = _b64d(body_b64)
        except (ValueError, TypeError) as exc:
            raise InvalidPayload("malformed") from exc
        if not hmac.compare_digest(sig, _sign(body, key)):
            raise InvalidPayload("bad signature")
        try:
            data = orjson.loads(body)
        except orjson.JSONDecodeError as exc:
            raise InvalidPayload("bad json") from exc
        if data.get("v") != VERSION:
            raise InvalidPayload("bad version")
        exp = int(data.get("exp", 0))
        if exp <= (now if now is not None else int(time.time())):
            raise ExpiredPayload("expired")
        return cls(
            scene=data["scene"],
            menu=data["menu"],
            action=data["action"],
            args=data.get("args") or {},
            uid=int(data["uid"]),
            exp=exp,
        )


def parse_action_id(action_id: str) -> tuple[str, str]:
    parts = action_id.split(ACTION_SEP, 2)
    if len(parts) != 3 or parts[0] != "menu":
        raise InvalidPayload("bad action id")
    return parts[1], parts[2]
