# Renderer 契约（bot ↔ limekuma-renderer）

契约源：渲染器仓的 `openapi.yaml`（唯一权威），本文件只记录调用约定与降级规则。模板仓：`DXkumaTeam/limekuma-renderer-templates`（运行时挂载，不得改 JSON 契约）。

## 传输与鉴权

- 回环地址 `RENDER_BASE_URL`（compose 只发布 `127.0.0.1`），头 `X-Render-Key: $RENDER_KEY`。
- 头 `X-Schema-Version: 1` 必须与端点 schema 精确匹配。
- 头 `X-Request-Id`：bot 生成 UUID，渲染器回显；日志与错误体同带。
- 请求/响应 `application/json` → `image/jpeg|image/gif`；请求体 ≤2 MiB。
- bot 只把渲染器当字节源，不解析图；尺寸由端点 schema 固定。

## 端点

现有（沿用）：`/render/record-card`、`/render/score-list`、`/render/bests`、`/render/chart-sheet`、`/render/record-sheet`、`/render/theory-sheet`。

新增（本仓提出，渲染器评审命名）：

| 端点                      | 请求 schema          | 用途                       | 场景                 |
| ------------------------- | -------------------- | -------------------------- | -------------------- |
| `/render/menu-poster`     | `MenuPosterData`     | 主菜单/功能页海报          | 群 + C2C，缓存 10min |
| `/render/setting-picker`  | `SettingPickerData`  | 姓名框/背景/头像选项拼图   | 两场景，缓存 10min   |
| `/render/gallery-caption` | `GalleryCaptionData` | 图库缩略图 + 编号 + 点赞数 | 群                   |
| `/render/queue-panel`     | `QueuePanelData`     | 机厅状态面板               | 群                   |
| `/render/wordle-board`    | `WordleBoardData`    | 猜歌盘面                   | 群                   |
| `/render/wordle-rank`     | `WordleRankData`     | 猜歌排行                   | 群                   |
| `/render/check-report`    | `CheckReportData`    | 科技检测报告               | 两场景               |
| `/render/uptime-chart`    | `UptimeChartData`    | 延迟曲线                   | 两场景               |
| `/render/cover-crop`      | `CoverCropData`      | 猜歌封面裁剪提示           | 群                   |

数据结构沿用 `Common` DTO 字段：玩家卡（name/dxRating/icon/plate/frame 及 URL）、成绩（achievements/rank/comboFlag/syncFlag/dxScore/dxRating）、B50（everRecords/currentRecords/user/player2）。字段级定义由各端点 schema 落定。

### 新端点 schema 草案

精确 required/limits 由渲染器 openapi 落定，下列字段为 bot 侧会发送的全集。可合入 openapi 的 `components.schemas` 草案见 `renderer-schemas.yaml`，由 `tests/contract/test_renderer_payloads.py` 用实际 payload 校验；合入后删除该文件。

- `MenuPosterData`：`title`、`scene`（group|c2c）。
- `SettingPickerData`：`kind`（frame|plate|icon）、`selected`、`items[{id,name,imageUrl}]`（≤25）。
- `GalleryCaptionData`：`itemId`、`likeCount`、`thumbnailUrl`、`nsfw`。
- `QueuePanelData`：`arcadeName`、`count`、`updatedAt`、`members[{name}]`、可选 `lastAction{operator,before}`；扩展 `arcades[{name,count,actionTimes,aliases,lines[]}]`、`timezone`。
- `WordleBoardData`：`openedChars[{char}]`、`used{pic,aud,opc}`、`contents[{index,titleMasked,isCorrect}]`；扩展 `opened[]`、`rows[{index,display,opened,correct,tips,pictures,audio,characters}]`、`timezone`。
- `WordleRankData`：`rows[{rank,name,score,times,isGuesser}]`、`scope`、`period`、`onBoardRate`、`footer`；扩展 `entries`（同 rows）。
- `CheckReportData`：`total`、`flagged[{id,title,diff,ra,achievements}]`、`flaggedCount`、`normalPercent`、`elapsed`、`averageMs`、`disclaimer`。
- `UptimeChartData`：`series[{ts,latencyMs,time,name}]`、`statusText`、`online`、`xLabel`、`yLabel`、`footer`；扩展 `namedSeries[{name,points}]`。
- `CoverCropData`：`index`、`jacketUrl`、`crop{x,y,w,h}`——坐标为原图局部块，渲染器取 `jacketUrl` 原位拼回。

## 错误

统一 JSON `{code, message, request_id, details?}`。码表沿用渲染器 `api-design.md`：`MASKED`→隐私文案、`NOT_FOUND`→查无文案、`OUT_OF_RANGE`→页码文案、`UNAUTHENTICATED`→绑定提示、`CONSENT_REQUIRED`→重新绑定、`BUSY`→稍后再试、`RENDER_FAILED`/`UPSTREAM_ERROR`→数据源异常、`NOT_IMPLEMENTED`/`INVALID_ARGUMENT`/`INVALID_TAG`/`INVALID_SCHEMA`→摘要降级并记日志。

## 超时、重试、降级、缓存

- 超时按端点分级：新增快捷端点 3 秒；`chart-sheet`/`record-sheet`/`theory-sheet` 静帧 30 秒；`record-card`/`score-list`/`bests` 动画 180 秒（服务端 60/150 秒）。
- 5xx/超时重试 1 次；4xx 不重试；`NOT_IMPLEMENTED` 虽为 501 也不重试（新端点未落地时省一轮超时）。
- 仍失败 → 摘要降级：markdown 关键字段 + 「稍后重试」；不保留旧文本全路径。
- 稳定图（menu-poster、setting-picker）内存缓存 10 分钟；动态图不缓存。
- 动画（B50 动态帧）失败按静帧端点再试一次。

## 已知契约差异（渲染器待改）

- `RecordCardData.extraInfo` 在 openapi 中声明为 `integer`，但 `RecordCard.svelte` 用 `fmt(...,2)` 展示 fit 原等级差与标准差，bot 会发送小数；请把 schema 放宽为 `number`，否则严格校验会 400。
- 新增九端点尚未进入 openapi（schema 草案见 `renderer-schemas.yaml`）；`check-report` 落地前 `科技含量` 恒走 markdown 摘要。

## 场景能力

- 群内 Card 发送未实机验证：video 群内默认 markdown+链接键，smoke 通过后开关切 card。
- 大图/GIF 另发媒体消息；面板一律单条 markdown 内嵌 ≤500px 静帧 + 键盘。

## 契约测试

- 渲染器仓 `fixtures/`（含 400 反例）由 `tests/contract/test_schema_fixtures.py` 逐字段校验；CI 拉取渲染器固定 ref 的 fixtures。新增端点先用 `renderer-schemas.yaml` + `test_renderer_payloads.py` 兜住。
- mock 注入 500、超时、各 4xx，验证重试与降级文案。
- 生成客户端：渲染器仓 `clients/python`（openapi-python-client）；bot 包装层注入 `X-Render-Key` 与 `X-Request-Id`，工厂默认鉴权方式需改写。

## 版本与发布

- 契约破坏性变更升 `X-Schema-Version`；模板滚动同步，不钉标签。
- 上线前 smoke：card 群发送、25 键上限、GIF、BUSY、大图、降级。
