import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

import nonebot
from nonebot.adapters.qq import Adapter as QQAdapter

from dxkuma_bot.config import settings

nonebot.init(
    driver="~fastapi+~httpx2",
    host=settings.host,
    port=settings.port,
    log_level=settings.log_level,
    command_start=settings.command_start_set,
    sqlalchemy_database_url=settings.sqlalchemy_database_url,
    qq_is_sandbox=settings.qq_is_sandbox,
    qq_bots=settings.qq_bots(),
)

driver = nonebot.get_driver()
driver.register_adapter(QQAdapter)

nonebot.load_plugins(
    str(
        Path(__file__).parent
        / "src"
        / "dxkuma_bot"
        / "adapters"
        / "nonebot"
        / "features"
    )
)


def _windows_selector_event_loop_factory() -> asyncio.AbstractEventLoop:
    return asyncio.SelectorEventLoop()


if __name__ == "__main__":
    if sys.platform == "win32":
        nonebot.run(loop=_windows_selector_event_loop_factory)
    else:
        nonebot.run()
