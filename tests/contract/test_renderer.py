from __future__ import annotations

from collections.abc import Iterator

import httpx2
import pytest

from .mock_services import Fault, RendererMock


@pytest.fixture
def renderer() -> Iterator[RendererMock]:
    mock = RendererMock().start()
    yield mock
    mock.stop()


@pytest.mark.asyncio
async def test_ok_roundtrip(renderer: RendererMock) -> None:
    async with httpx2.AsyncClient() as client:
        response = await client.post(
            f"{renderer.url}/render/record-card",
            headers={"X-Render-Key": "test-key", "X-Request-Id": "rid-1"},
            json={"songId": 1},
        )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-request-id"] == "rid-1"


@pytest.mark.asyncio
async def test_key_required(renderer: RendererMock) -> None:
    async with httpx2.AsyncClient() as client:
        response = await client.post(f"{renderer.url}/render/bests", json={})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_fault_then_recover(renderer: RendererMock) -> None:
    renderer.faults.append(Fault(status=500, code="RENDER_FAILED"))
    async with httpx2.AsyncClient() as client:
        first = await client.post(
            f"{renderer.url}/render/bests",
            headers={"X-Render-Key": "test-key"},
            json={},
        )
        second = await client.post(
            f"{renderer.url}/render/bests",
            headers={"X-Render-Key": "test-key"},
            json={},
        )
    assert first.status_code == 500
    assert second.status_code == 200
