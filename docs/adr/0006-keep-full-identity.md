# 保留完整的 User/Identity/Group/GroupIdentity

**Status**: accepted

即使只剩 QQ 一个平台，仍保留内部 User/Group 与平台身份中间表，业务外键继续用内部 ID，平台列恒为 `qqapi`。

原因：切换数据以旧内部 ID 为键接管，保留它们让迁移与回滚可逆；未来换 appid、加第二个应用或平台时不需要再加对照表。代价是每次身份解析多一层 join，可接受。
