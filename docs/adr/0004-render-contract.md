# 渲染走 HTTP 模板契约，模板独立成仓

**Status**: accepted

机器人通过回环地址调用 limekuma renderer，持 `X-Render-Key`；请求为模板名 + 结构化 JSON，响应为图像/GIF 字节。JSON 契约与路由由渲染器仓的 OpenAPI 唯一拥有，`X-Schema-Version` 校验；渲染模板放独立仓 `DXkumaTeam/limekuma-renderer-templates`（公开、AGPL），运行时挂载，布局破坏性变更才升 schema 版本。新增模板=渲染器 PR + 模板仓 PR。

失败与超时（3 秒，5xx/超时单次重试）走摘要降级：markdown 关键字段 + 稍后重试提示。大图与 GIF 另发媒体消息；面板用单条 markdown 内嵌 ≤500px 静帧 + 键盘。稳定模板图在 bot 内存缓存 10 分钟。共享错误码（`MASKED`/`NOT_FOUND`/`UNAUTHENTICATED`/`CONSENT_REQUIRED`/`UPSTREAM_ERROR`/`RENDER_FAILED`/`BUSY`）逐码映射用户文案。

原因：模板运行时挂载让设计迭代不进 bot 发布；schema 与校验留在渲染器，避免两边各持一份契约。
