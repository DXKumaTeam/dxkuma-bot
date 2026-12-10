# 迪拉熊Bot - DXKuma Bot

来自启程区域的白色小熊，面向舞萌DX玩家提供一站式服务。

本仓库是 dxkuma-bot 的重写版本：只面向 QQ 官方机器人平台，消息以渲染图像与 QQ 原生组件（markdown、键盘、卡片）呈现；玩家数据经 Lemonkuma 获取，图像经 limekuma 渲染。

- 旧仓库（归档基线）：`freeze/2026-12-10`
- 领域术语：[CONTEXT.md](CONTEXT.md)
- 架构决策：[docs/adr](docs/adr)
- 服务契约：[docs/contracts](docs/contracts)
- 冻结行为对照：[docs/refactor/frozen-behavior.md](docs/refactor/frozen-behavior.md)

## 技术栈

- NoneBot2 + 自维护的 QQ 适配器硬分叉（钉 commit）
- PostgreSQL（nonebot-plugin-orm）
- 渲染服务：limekuma renderer（`X-Render-Key`，回环）
- 玩家数据服务：Lemonkuma Prober（OAuth device_code / on-behalf-of）

## 结构

```
src/dxkuma_bot/
  domain/          领域模型与规则
  application/     用例编排：命令注册表、交互路由、渲染编排
  adapters/        nonebot 入口与功能、QQ 消息构建、服务客户端、数据库、存储
  infra/           配置、加密、日志、限流
docs/contracts/    renderer / lemonkuma 契约与 mock 说明
scripts/           迁移与运维脚本
tests/             单测与契约测试
```

## 启动

1. 复制 `example.env` 为 `.env` 并填写。
2. `uv sync`
3. `uv run python bot.py`

需要先启动 limekuma renderer（或 `docker compose up` 一并启动）与本机可连的 PostgreSQL。

## 开发与测试

- `uv run ruff check .`、`uv run ty check`、`uv run pytest -q` 必须全绿。
- payload 契约校验需渲染器仓：`RENDER_FIXTURES=<limekuma-renderer>/fixtures uv run pytest -q tests/contract`（CI 自动 checkout 并执行）。

## 开源协议

AGPL-3.0-or-later，见 [LICENSE](LICENSE)。
