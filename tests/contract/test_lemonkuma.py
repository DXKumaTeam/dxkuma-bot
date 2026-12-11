from __future__ import annotations

from collections.abc import Iterator

import httpx
import httpx2
import pytest

from .mock_services import LemonkumaMock


@pytest.fixture
def lemon() -> Iterator[LemonkumaMock]:
    mock = LemonkumaMock().start()
    yield mock
    mock.stop()


@pytest.mark.asyncio
async def test_device_flow_then_ticket(lemon: LemonkumaMock) -> None:
    async with httpx2.AsyncClient() as client:
        start = await client.post(
            f"{lemon.url}/oauth/device_authorization",
            json={
                "client_id": "bot",
                "client_secret": "secret",
                "scope": "records.read",
                "subject_ref": "ref:abc",
            },
        )
        code = start.json()["device_code"]
        pending = await client.post(
            f"{lemon.url}/oauth/token",
            json={
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "device_code": code,
            },
        )
        assert pending.json()["error"] == "authorization_pending"

        lemon.approve(code)
        done = await client.post(
            f"{lemon.url}/oauth/token",
            json={
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "device_code": code,
            },
        )
        assert "access_token" in done.json()

        exchanged = await client.post(
            f"{lemon.url}/oauth/token",
            json={
                "grant_type": "urn:ietf:params:oauth:grant-type:on-behalf-of",
                "subject_ref": "ref:abc",
            },
        )
        ticket = exchanged.json()["access_token"]
        data = await client.get(
            f"{lemon.url}/players/ref:abc/bests",
            headers={"Authorization": f"Bearer {ticket}"},
        )
    assert data.status_code == 200


@pytest.mark.asyncio
async def test_unauthenticated(lemon: LemonkumaMock) -> None:
    async with httpx2.AsyncClient() as client:
        response = await client.get(f"{lemon.url}/players/me")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_record_always_sends_song_type(lemon: LemonkumaMock) -> None:
    from dxkuma_bot.adapters.http.lemonkuma import LemonClient

    async with httpx.AsyncClient(base_url=lemon.url) as http:
        client = LemonClient(http)
        payload = await client.record("ref:abc", 1234, "dx")
    assert payload["path"] == "/players/ref:abc/records/1234?song_type=dx"


@pytest.mark.asyncio
async def test_import_lxns_uses_bearer_ticket(lemon: LemonkumaMock) -> None:
    from dxkuma_bot.adapters.http.lemonkuma import LemonClient

    async with httpx.AsyncClient(base_url=lemon.url) as http:
        payload = await LemonClient(http).import_lxns("ref:abc", "123", "good")
    assert payload["imported"] is True
    assert "/links/lxns/import" in lemon.calls


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("token", "code"),
    [("bad", "INVALID_ARGUMENT"), ("unbound", "NOT_FOUND"), ("forbidden", "FORBIDDEN")],
)
async def test_import_lxns_errors(lemon: LemonkumaMock, token: str, code: str) -> None:
    from dxkuma_bot.adapters.http.lemonkuma import LemonClient, LemonError

    async with httpx.AsyncClient(base_url=lemon.url) as http:
        with pytest.raises(LemonError) as excinfo:
            await LemonClient(http).import_lxns("ref:abc", "123", token)
    assert excinfo.value.code == code


@pytest.mark.asyncio
async def test_retries_once_on_5xx(lemon: LemonkumaMock) -> None:
    from dxkuma_bot.adapters.http.lemonkuma import LemonClient

    lemon.fail_next = 1
    async with httpx.AsyncClient(base_url=lemon.url) as http:
        payload = await LemonClient(http).record("ref:abc", 1234, "dx")
    assert payload["path"].endswith("song_type=dx")


@pytest.mark.asyncio
async def test_5xx_twice_raises_upstream_error(lemon: LemonkumaMock) -> None:
    from dxkuma_bot.adapters.http.lemonkuma import LemonClient, LemonError

    lemon.fail_next = 2
    async with httpx.AsyncClient(base_url=lemon.url) as http:
        with pytest.raises(LemonError) as excinfo:
            await LemonClient(http).record("ref:abc", 1234, "dx")
    assert excinfo.value.code == "UPSTREAM_ERROR"
