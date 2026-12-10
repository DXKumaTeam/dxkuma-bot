# 玩家身份绑定走 Lemonkuma OAuth，主体用内部用户 ID

**Status**: accepted

绑定分两段：`device_code` 只用于建立授权，之后一律用机密客户端的 `on-behalf-of` 换 5 分钟票并本地缓存。主体引用为 `ref:sha256(client_id + ":" + 用户内部ID)`；bot 不存 refresh token。`绑定` 无参：bot 在气泡内给出授权链接与 `user_code` 并轮询 `/oauth/token`；成功或过期时 recall 码消息；`解绑` 走撤销。`consent_required`（含 scope 不足）视为未绑定并转重新绑定。scope 起步 `records.read`，同步另申请 `sync.trigger`。

存量 LXNS 个人令牌经 Lemonkuma 的一次性导入端点迁移（issues 阻塞期间 device 是唯一路径），导入成功后不再由 bot 直连使用。`user_configs.legacy_qq_id` 只作 `binding_label` 的脱敏来源。masking 规则归 Lemonkuma，bot 不再维护 `allow_other`。

原因：DivingFish 开发者令牌 2027-01-01 停用，两家上游都收敛到 OAuth；内部 ID 作主体让换平台/换号不重绑。
