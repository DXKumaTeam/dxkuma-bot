# 迁移脚本

从冻结旧库导出并写入新库。规则见 `docs/refactor/frozen-behavior.md` 数据迁移节：

- 用户域全表；QQ 官方（`qq_api`）平台身份保留并改写为 `qqapi`；OneBot 身份丢弃。
- 群域仅迁有 `qq_api` 群身份的群；OneBot-only 群数据留 bundle。
- Fernet 密文用 `OLD_FERNET_KEY` 解密、当前 `FERNET_KEY` 重加密。
- `hash_salt` 与 `HASH_SALT` 必须一致（群哈希匹配依赖它）。
- 脚本先 dry-run 输出各表行数与跳过项，再写库。

用法：

```
export LEGACY_DB_URL=postgresql+psycopg://...
export TARGET_DB_URL=postgresql+psycopg://...
export OLD_FERNET_KEY=... FERNET_KEY=... HASH_SALT=...
uv run python scripts/migrate_legacy/migrate.py --dry-run
uv run python scripts/migrate_legacy/migrate.py
```

dry-run 不写库，只统计；正式运行要求目标库为空（`--allow-nonempty` 可覆盖）。Postgres 会在结尾用 `setval` 把显式主键的序列推到 `max(id)`；SQLite 演练库跳过该步。

已用 SQLite 构造旧库做过一次 dry-run + 正式演练：qq_api→qqapi、群哈希映射、Fernet 重加密、subject_ref/label 与 wordle/机厅映射均验证通过。
