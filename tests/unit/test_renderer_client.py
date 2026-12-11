from __future__ import annotations

from collections.abc import Iterator

import httpx2
import pytest

from dxkuma_bot.adapters.http.renderer import RenderClient, RenderError
from tests.contract.mock_services import Fault, RendererMock


@pytest.fixture
def renderer() -> Iterator[RendererMock]:
    mock = RendererMock().start()
    yield mock
    mock.stop()


def client_for(mock: RendererMock) -> RenderClient:
    return RenderClient(
        client=httpx2.AsyncClient(
            base_url=mock.url, headers={"X-Render-Key": "test-key"}
        )
    )


@pytest.mark.asyncio
async def test_retries_5xx_once(renderer: RendererMock) -> None:
    renderer.faults.append(Fault(status=500, code="RENDER_FAILED"))
    client = client_for(renderer)
    rendered = await client.render("bests", {})
    assert rendered.content
    assert len(renderer.requests) == 2


@pytest.mark.asyncio
async def test_no_retry_on_4xx(renderer: RendererMock) -> None:
    renderer.faults.append(Fault(status=400, code="INVALID_SCHEMA"))
    client = client_for(renderer)
    with pytest.raises(RenderError) as exc:
        await client.render("bests", {})
    assert exc.value.code == "INVALID_SCHEMA"
    assert len(renderer.requests) == 1


@pytest.mark.asyncio
async def test_no_retry_on_not_implemented(renderer: RendererMock) -> None:
    renderer.faults.append(Fault(status=501, code="NOT_IMPLEMENTED"))
    client = client_for(renderer)
    with pytest.raises(RenderError) as exc:
        await client.render("menu-poster", {})
    assert exc.value.code == "NOT_IMPLEMENTED"
    assert len(renderer.requests) == 1


@pytest.mark.asyncio
async def test_stable_cache(renderer: RendererMock) -> None:
    client = client_for(renderer)
    first = await client.render("menu-poster", {}, cache_key="k")
    second = await client.render("menu-poster", {}, cache_key="k")
    assert first.content == second.content
    assert len(renderer.requests) == 1
