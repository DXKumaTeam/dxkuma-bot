import nonebot

nonebot.init(
    driver="~fastapi+~httpx2",
    sqlalchemy_database_url="sqlite+aiosqlite:///:memory:",
    environment="test",
    alembic_startup_check=False,
)
nonebot.load_plugin("nonebot_plugin_orm")
