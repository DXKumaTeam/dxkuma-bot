from __future__ import annotations

from collections.abc import Iterator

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
