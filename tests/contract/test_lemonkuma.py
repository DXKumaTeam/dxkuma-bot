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
    from dxkuma_bot.adapters.http.lemonkuma import LemonClient

    async with httpx.AsyncClient(base_url=lemon.url) as http:
        client = LemonClient(http)
        start = await client.device_authorization("ref:abc", label="QQ 12****34")
        assert await client.poll_device(start.device_code) == "pending"

        lemon.approve("ref:abc")
        assert await client.poll_device(start.device_code) is not None

        ticket = await client.ticket("ref:abc")
        obo_form = lemon.forms[-1]
        assert obo_form["grant_type"] == "on-behalf-of"
        assert obo_form["subject"] == "ref:abc"

        data = await http.get(
            "/players/ref:abc/bests",
            headers={"Authorization": f"Bearer {ticket}"},
        )

    assert data.status_code == 200
    start_form = lemon.forms[0]
    assert start_form["subject_ref"] == "ref:abc"
    assert start_form["binding_label"] == "QQ 12****34"


@pytest.mark.asyncio
async def test_revoke_sends_subject_form(
    lemon: LemonkumaMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dxkuma_bot.adapters.http.lemonkuma import LemonClient
    from dxkuma_bot.config import settings

    monkeypatch.setattr(settings, "lemonkuma_client_id", "bot")
    monkeypatch.setattr(settings, "lemonkuma_client_secret", "secret")
    async with httpx.AsyncClient(base_url=lemon.url) as http:
        client = LemonClient(http)
        await client.ticket("ref:abc")
        await client.revoke("ref:abc")

    assert lemon.revoked == ["ref:abc"]
    assert lemon.forms[-1] == {
        "client_id": "bot",
        "client_secret": "secret",
        "subject": "ref:abc",
    }
    assert "token" not in lemon.forms[-1]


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
