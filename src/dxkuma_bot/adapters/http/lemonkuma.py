from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

import httpx

from dxkuma_bot.config import settings

DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
OBL_GRANT = "on-behalf-of"


class LemonError(Exception):
    def __init__(self, code: str, status: int | None = None):
        super().__init__(code)
        self.code = code
        self.status = status


class ConsentRequired(LemonError):
    def __init__(self) -> None:
        super().__init__("CONSENT_REQUIRED", 401)


@dataclass
class DeviceStart:
    device_code: str
    user_code: str
    verification_uri: str
    expires_in: int
    interval: int


@dataclass
class _Ticket:
    value: str
    expires: float


class LemonClient:
    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client or httpx.AsyncClient(
            base_url=settings.lemonkuma_base_url, timeout=3.0
        )
        self._tickets: dict[str, _Ticket] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def device_authorization(
        self, subject_ref: str, *, label: str | None = None
    ) -> DeviceStart:
        body = {
            "client_id": settings.lemonkuma_client_id,
            "client_secret": settings.lemonkuma_client_secret,
            "scope": settings.lemonkuma_scopes,
            "subject_ref": subject_ref,
        }
        if label:
            body["binding_label"] = label
        response = await self._client.post("/oauth/device_authorization", data=body)
        if response.status_code >= 400:
            raise LemonError("UPSTREAM_ERROR", response.status_code)
        data = response.json()
        return DeviceStart(
            device_code=data["device_code"],
            user_code=data["user_code"],
            verification_uri=data["verification_uri"],
            expires_in=data.get("expires_in", 300),
            interval=data.get("interval", 5),
        )

    async def poll_device(self, device_code: str) -> str | None:
        """Return 'pending' | 'slow_down' | None on denied/expired."""
        response = await self._client.post(
            "/oauth/token",
            data={
                "grant_type": DEVICE_GRANT,
                "device_code": device_code,
                "client_id": settings.lemonkuma_client_id,
                "client_secret": settings.lemonkuma_client_secret,
            },
        )
        if response.status_code >= 400:
            error = response.json().get("error", "")
            if error == "authorization_pending":
                return "pending"
            if error == "slow_down":
                return "slow_down"
            if error == "access_denied":
                return None
            return None
        return response.json().get("access_token", "")

    async def ticket(self, subject_ref: str) -> str:
        cached = self._tickets.get(subject_ref)
        if cached and cached.expires > time.monotonic():
            return cached.value
        lock = self._locks.setdefault(subject_ref, asyncio.Lock())
        async with lock:
            cached = self._tickets.get(subject_ref)
            if cached and cached.expires > time.monotonic():
                return cached.value
            response = await self._client.post(
                "/oauth/token",
                data={
                    "grant_type": OBL_GRANT,
                    "subject": subject_ref,
                    "client_id": settings.lemonkuma_client_id,
                    "client_secret": settings.lemonkuma_client_secret,
                },
            )
            if response.status_code in (400, 401):
                raise ConsentRequired()
            if response.status_code >= 400:
                raise LemonError("UPSTREAM_ERROR", response.status_code)
            data = response.json()
            value = data["access_token"]
            self._tickets[subject_ref] = _Ticket(
                value, time.monotonic() + max(data.get("expires_in", 300) - 30, 30)
            )
            return value

    async def get(
        self, path: str, subject_ref: str, *, retry_auth: bool = True
    ) -> dict:
        for attempt in range(2):
            try:
                return await self._get_once(path, subject_ref, retry_auth=retry_auth)
            except LemonError as exc:
                retryable = exc.code == "TIMEOUT" or (
                    exc.status is not None and exc.status >= 500
                )
                if retryable and attempt == 0:
                    continue
                raise
        raise LemonError("UPSTREAM_ERROR")

    async def _get_once(self, path: str, subject_ref: str, *, retry_auth: bool) -> dict:
        ticket = await self.ticket(subject_ref)
        try:
            response = await self._client.get(
                path, headers={"Authorization": f"Bearer {ticket}"}
            )
        except httpx.TimeoutException as exc:
            raise LemonError("TIMEOUT") from exc
        if response.status_code == 401 and retry_auth:
            self._tickets.pop(subject_ref, None)
            return await self._get_once(path, subject_ref, retry_auth=False)
        if response.status_code == 401:
            raise ConsentRequired()
        if response.status_code == 404:
            raise LemonError("NOT_FOUND", 404)
        if response.status_code == 403:
            raise LemonError("MASKED", 403)
        if response.status_code == 409:
            raise LemonError("AMBIGUOUS_SONG", 409)
        if response.status_code == 429:
            raise LemonError("RATE_LIMITED", 429)
        if response.status_code >= 400:
            raise LemonError("UPSTREAM_ERROR", response.status_code)
        return response.json()

    async def profile(self, subject_ref: str) -> dict:
        return await self.get(f"/players/{subject_ref}/profile", subject_ref)

    async def bests(self, subject_ref: str) -> dict:
        return await self.get(f"/players/{subject_ref}/bests", subject_ref)

    async def records(self, subject_ref: str, page: int = 1) -> dict:
        return await self.get(
            f"/players/{subject_ref}/records?page={page}", subject_ref
        )

    async def all_records(self, subject_ref: str) -> dict:
        return await self.get(f"/players/{subject_ref}/records/all", subject_ref)

    async def record(
        self, subject_ref: str, song_id: int, song_type: str | None = None
    ) -> dict:
        path = f"/players/{subject_ref}/records/{song_id}"
        if song_type:
            path += f"?song_type={song_type}"
        return await self.get(path, subject_ref)

    async def import_lxns(
        self, subject_ref: str, external_id: str, personal_token: str
    ) -> dict:
        ticket = await self.ticket(subject_ref)
        try:
            response = await self._client.post(
                "/links/lxns/import",
                headers={"Authorization": f"Bearer {ticket}"},
                json={"external_id": external_id, "personal_token": personal_token},
            )
        except httpx.TimeoutException as exc:
            raise LemonError("TIMEOUT") from exc
        if response.status_code == 400:
            raise LemonError("INVALID_ARGUMENT", 400)
        if response.status_code == 401:
            raise ConsentRequired()
        if response.status_code == 403:
            raise LemonError("FORBIDDEN", 403)
        if response.status_code == 404:
            raise LemonError("NOT_FOUND", 404)
        if response.status_code >= 400:
            raise LemonError("UPSTREAM_ERROR", response.status_code)
        return response.json()

    async def revoke(self, subject_ref: str) -> None:
        self._tickets.pop(subject_ref, None)
        response = await self._client.post(
            "/oauth/revoke",
            data={
                "client_id": settings.lemonkuma_client_id,
                "client_secret": settings.lemonkuma_client_secret,
                "subject": subject_ref,
            },
        )
        if response.status_code >= 400:
            raise LemonError("UPSTREAM_ERROR", response.status_code)

    async def aclose(self) -> None:
        await self._client.aclose()


lemon_client = LemonClient()
