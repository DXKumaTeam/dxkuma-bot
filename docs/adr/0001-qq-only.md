# 只保留 QQ 官方平台，移除 OneBot v11

**Status**: accepted

重写后只注册 QQ 官方适配器（自维护硬分叉）。OneBot v11 适配器、共睹凭证、双向验证码绑定、群关联、`绑定QQ`、合并转发、`music_custom`、JSON ark、mark_read 等 OneBot 专属实现全部移除。

原因：目标呈现（markdown、键盘、卡片、InputNotify）全部是 QQ 官方能力，跨端降级呈现要维护两套；现有群可在切换前迁到官方机器人。代价：OneBot-only 群没有 QQ group_openid，其群域数据只能在 bundle 里留档（见 ADR-0004 的迁移规则）。保留 uninfo 与 alconna 作为既有抽象，避免一次性重写解析与场景代码。
