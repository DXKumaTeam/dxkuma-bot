# 迁移演练记录 2026-12-12（本地夹具）

本轮为脚本级预演，源库是用旧库模型 + 夹具行建出的本地库，不是生产快照。目的是在动 staging 前跑通脚本、暴露映射缺陷。

## 环境

- 本机临时 PostgreSQL 19 集群 `127.0.0.1:55432`，库 `olddb` / `newdb`，各自按对应模型建出 29 张表。
- 夹具覆盖：3 个用户、4 条 identities、2 条 openid_binding（其中 `999` 无身份，走建用户分支）、两个群（一个仅 OneBot 身份）、群身份、机厅及群哈希绑定、猜歌、星星、图库点赞（同一 item 三条哈希）、behavior_logs、Fernet 密文令牌。
- `--fernet-key` / `--hash-salt` 用本轮生成的练习旧值，`--new-fernet-key` 另生成新值；夹具里的密文与哈希按旧值预生成。

## 轮次

1. dry-run → dry-run：两次输出逐表一致（`copied`、`source`、`verify`、各项跳过计数全同）。
2. 正式跑（去 `--dry-run`，保留 `--reset`）：exit 0，无 ERROR，`迁移完成`。

## 结果

- `created_users: 1`（`openidNEW`/`999` 无 QQ 身份，建新用户 + `qq_client` 弱身份 verified=false + `qqapi` 身份 verified=true）。
- `openid_binding.resolved: 2`；`hash.remapped: 4`；`hash.unmatched: 0`；`token.decrypt_failed: 0`。
- 令牌用旧密钥解密、新密钥重加密，用新密钥回读得到预期明文；`qq_api` 统一为 `qqapi`；`star_actions.before/after` 与 `wordle_*_count` 改名落位；`arcade_bindings.group_hash` 全部解析成 `group_id`（未匹配 0）。
- `groups.onebot_only: 1`：仅 OneBot 身份的群与其群身份被排除，其余群的两条平台身份保留。
- `user_bindings` 为每个用户预置 `subject_ref=ref:sha256(client_id:用户id)` 与 `unbound`，抽样重算一致。
- `deduped:gallery_poll: 1`：同一用户两个适配器对同一 item 的重复投票合并为一行，保留最早 `created_at`；去重后 `(item_id,user_hash)` 唯一。
- 所有序列等于表内 max(id)，无回填缺口。

## 本轮修出的脚本缺陷

1. `star_actions.before_balance/after_balance` 未映射到新列名，首次正式跑报 `UndefinedColumn`。已加显式改名。
2. 哈希改写会让同一用户的多身份哈希撞 `gallery_poll` 的 `(item_id,user_hash)` 唯一约束。已改为按时间排序去重并计数，不再算主键冲突。
3. `verify` 把去重行算进应写入数导致误报。已改回以实际写入数为期望。
4. 原有 `scripts/migrate_legacy/migrate.py` 与单文件脚本并存；已删旧包，把其独有能力并入单文件：新密钥重加密、仅保留有 `qqapi` 身份群、`subject_ref` 预生成、`user_bindings` 覆盖全部用户。

## 结论与后续

脚本在夹具库上完整跑通，映射、解密、去重、序列回填均可复现。下一步按 `migration.md` 在 staging 用生产快照连跑三轮；夹具覆盖不到的脏数据（孤儿外键、坏密文、未匹配哈希）以 staging 统计为准。
