# Lemonkuma 契约（bot ↔ Lemonkuma Prober）

Lemonkuma 是同级 Prober（非上游包装）。bot 以 OAuth 机密客户端身份访问其玩家数据；静态曲库/别名/chart-stats/资产 URL 由 bot 直连上游，不经过 Lemonkuma。

## 客户端登记

- 环境变量 `LEMONKUMA_BASE_URL`、`LEMONKUMA_CLIENT_ID`、`LEMONKUMA_CLIENT_SECRET`。
- 权限：`profile.read`、`records.read`、`records.write`（仅用于存量密钥导入）；同步另行申请 `sync.trigger`。

## 绑定（device_code + on-behalf-of）

`/oauth/*` 一律 `application/x-www-form-urlencoded`（服务端 `ReadFormAsync`），凭据放表单或 Basic；`/links/lxns/import` 例外，仍是 JSON。

1. `POST /oauth/device_authorization`（表单）：`client_id`、`client_secret`、`scope`、`subject_ref=ref:sha256(client_id + ":" + 用户内部ID)`、可选 `binding_label`（`QQ 11****14`）。
2. bot 在消息内同显 `verification_uri` 与 `user_code`，启动轮询 `POST /oauth/token`（表单 `grant_type=urn:ietf:params:oauth:grant-type:device_code`）。
3. `authorization_pending` 继续；`slow_down` 间隔 +5s（上限 5s 起）；`access_denied` 结束；`expired_token` 重发。
4. 成功：recall 码消息，发成功消息（超出被动窗口则下次交互补报），存 subject ref 与绑定状态；不存 refresh token。
5. 日常取票：`POST /oauth/token`（表单）`grant_type=on-behalf-of`、`subject=ref:...`，票缓存在过期前。`consent_required` / `scope not granted` → 视为未绑，转重新绑定。
6. 解绑：`POST /oauth/revoke`（表单）`{client_id, client_secret, subject}`，不传 token；服务端按 subject 撤销整条授权，未知/已撤销也回 200（幂等）；bot 清 subject 与票缓存。

存量 LXNS 个人令牌：`POST /links/lxns/import`（JSON `{external_id, personal_token}`；Lemonkuma #17；Bearer 应用票，需 `records.write`）。bot 的「绑定落雪」命令要求用户先完成 OAuth 绑定，以内部用户 ID 作 `external_id`；无效密钥 400 → 提示重发，404 → 要求重新绑定，同步 401 转 NeedsReexchange；成功响应 `{imported, reason, subject, state}`，`reason` 仅 `imported` | `oauth_link_exists`；上游拒绝密钥一律 400 `INVALID_ARGUMENT`（不会是 401）。已有 OAuth 链接时 `imported:false`，`state=Active` 告知无需覆盖，其余按 `reason` 提示重绑；同步期密钥失效为 502 `UPSTREAM_ERROR`，按 NeedsReexchange 提示重发。

## 数据端点

- `GET /players/me`
- `GET /players/{subject_ref}/profile`
- `GET /players/{subject_ref}/bests`
- `GET /players/{subject_ref}/records?page=`（1 基，每页 50）
- `GET /players/{subject_ref}/records/all`（科技检测；1 基、每页 50；超过 10,000 行截断）
- `GET /players/{subject_ref}/records/{song_id}?song_type=standard|dx|utage`

单曲端点缺省 `song_type` 时：该 id 只有一种谱面就直接返回；SD/DX 同号都有记录则 409 `AMBIGUOUS_SONG`，`details.options` 给出可取值。

DTO 使用 Lemonkuma `Common` 模型（User/Record/Song/Chart/Notes，含 `mayMasked`）。掩码规则在服务端：被掩码时返回 `MASKED`；`allow_other` 仍取 bot 本地配置（与旧行为一致）。

实现状态（2026-12-11）：上述玩家端点均已落地；单曲端点请始终带 `song_type`，消歧错误为 409 `AMBIGUOUS_SONG`。bot 从静态曲库类型映射 `standard|dx|utage` 后再查，`_record_ids` 的大小写重试仅作兜底；归一化层继续容忍扁平 LXNS/DF 记录。

## 错误

统一 `{code, message, request_id, details?}`：`MASKED`、`NOT_FOUND`、`UNAUTHENTICATED`、`FORBIDDEN`、`CONSENT_REQUIRED`、`UPSTREAM_ERROR`、`RATE_LIMITED`、`INVALID_ARGUMENT`、`AMBIGUOUS_SONG`。401 先刷新票据重试一次；429 不重试。

## 超时与降级

3 秒超时；5xx/超时单次重试；失败走摘要降级并给「稍后重试」。绑定轮询不计入渲染超时。服务端对上游调用同样 3 秒超时、5xx/超时单次重试，429 单次不重试。

## 静态数据（直连上游）

song list、alias、chart_stats、icon/plate/frame/jacket 资源列表与 `assets2.lxns.net` 等资产 URL 由 bot 现有上游客户端/URL 构造；不建 Lemonkuma 公共资源端点。

## 契约测试

`tests/contract/test_lemonkuma.py` 使用 mock server 覆盖：device 轮询各态、on-behalf-of 缓存、consent_required、masked、401 刷新、429、5xx 单次重试、超时降级。mock 见 `tests/contract/mock_services.py`。
