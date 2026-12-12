# 数据迁移与演练

脚本：`scripts/migrate_legacy.py`（旧库 → 新库，PostgreSQL）。演练与正式切换同一脚本，区别只在 `--dry-run`。

## 表与变换

按冻结清单数据节全量复制；新表结构除下列变换外与旧库同构：

| 旧 | 新 | 变换 |
| --- | --- | --- |
| `identities.platform` / `pending_*.platform` | 同列 | `qq_api` → `qqapi`，`qq_client` 保留；openid_binding 并入 identities（`qqapi`，verified=true），QQ 号经 identities 反查用户，反查不到则建用户 + `qq_client` 弱身份 |
| `user_configs.lx_personal_token` | 同列 | 旧 Fernet 密文用 `--fernet-key`（旧 `FERNET_KEY`）解密，再用 `--new-fernet-key`（新 `FERNET_KEY`）重加密；失败计数并置空 |
| `user_configs` 行 | `user_bindings` 行 | 每个用户预置 `status=unbound`；给了 `--client-id` 时按 `ref:sha256(client_id:用户id)` 预生成 `subject_ref`；`legacy_qq_id` 脱敏进 `binding_label` |
| `gallery_poll.user_hash` / `behavior_logs.user_hash` | 同列 | 旧值按外部标识哈希；按 identities/legacy_qq_id/openid_binding 反查用户后改写为 `hash("user:<内部id>")`，查不到保留旧值并计数 |
| `gallery_poll` 行 | 同表 | 改写哈希后按 `(item_id, user_hash)` 去重（同一用户两个适配器都投过票会撞新唯一约束），保留 `created_at` 最早一行，计数 `deduped:gallery_poll` |
| `groups` / `group_identities` | 同表 | 仅保留有 `qqapi` 群身份的群；OneBot-only 群计数 `groups.onebot_only`，其词锁/图库/机厅数据随群过滤 |
| `arcade_bindings.group_hash` | `group_id` | 对每个 group_identities.external_id 重算 HMAC 匹配；匹配不到计数跳过 |
| `arcade_last_actions.group_id/operator_id` | 同名列 | 外部标识反查 groups/identities；任一缺失计数跳过 |
| `wordle_game_contents.pic_times/aud_times/opc_times` | `pic_count/aud_count/opc_count` | 改名 |
| `star_actions.before_balance/after_balance` | `before/after` | 改名 |

`--hash-salt` 必须传旧库的 `HASH_SALT`，否则哈希反查全落空；源库有令牌时两个 Fernet 参数都必填。

## 安全机制

- 源、目标各一个事务，源为 repeatable read；任一张表「应写入 ≠ 目标实际」或主键冲突即回滚。
- 目标表非空默认拒绝，`--reset` 才 TRUNCATE（仅 staging）。
- 结束前按 `pg_get_serial_sequence` 回填所有序列。
- 统计输出含 `copied/source/verify` 与各类跳过计数，可逐表核对。

## staging 演练（每轮）

本机 staging 已建：临时集群 `127.0.0.1:55432`（数据 `.tmp/pgdata`，已 gitignore），空库 `staging_old` / `staging_new`（后者已有新 schema）。集群没在跑时先：

```bash
/c/Program\ Files/PostgreSQL/19/bin/pg_ctl -D .tmp/pgdata -o "-p 55432 -h 127.0.0.1" -l .tmp/pg.log start
```

快照到位后恢复进 `staging_old`（两者都要求空库）：

```bash
/c/Program\ Files/PostgreSQL/19/bin/pg_restore -h 127.0.0.1 -p 55432 -U postgres \
  --no-owner --no-privileges -d staging_old pgdump文件
# 纯 SQL：psql -h 127.0.0.1 -p 55432 -U postgres -d staging_old -f 快照.sql
```

1. 每轮前 `--reset` 清空 `staging_new`；旧库由生产最新快照恢复。
2. 连续两次 dry-run：

   ```bash
   uv run python scripts/migrate_legacy.py --source "$OLD" --target "$NEW" \
     --fernet-key "$OLD_FERNET_KEY" --new-fernet-key "$FERNET_KEY" \
     --hash-salt "$OLD_HASH_SALT" --client-id "$LEMONKUMA_CLIENT_ID" \
     --dry-run --reset
   ```

   两次输出逐表一致（重点：`copied`、`hash.unmatched`、`arcade_* skipped`、`groups.onebot_only`）。
3. 第三次正式跑：同命令去掉 `--dry-run`、保留 `--reset`（staging 每轮重来）。
4. 核对：`copied` 与 `source` 差值只出现在预期跳过项；`deduped:gallery_poll` 与 `groups.onebot_only` 每行有解释；`token.decrypt_failed=0`；`hash.unmatched` 为 0 或全部落在 2026-08 旧盐轮换前。
5. 起新 bot，跑绑定/成绩/图库点赞/机厅/猜歌读路径与 `smoke.md` 相关项；确认旧点赞去重、机厅群绑定、词锁仍有效。
6. 全量通过记一轮；产出一份 `docs/refactor/rehearsal-<date>.md` 记录计数与结论。

至少三轮，任一轮失败修脚本后从第 1 步重来。

## 切换窗口

`cutover.md` 第 3 步使用同命令，正式模式，不带 `--reset`（目标为空库）。失败按 runbook 回滚。

## 已知边界

- 旧库存在、但新库无对应身份的进行中猜歌：`wordle_games` 只迁 group_identities 里存在的群。
- `hash_salt` 历史轮换过（生产 2026-08 前）：旧盐不可得的旧哈希反查不到，原样保留 `user_hash`（计数 `hash.unmatched`）。这些用户的历史点赞/日志不与新 `user:<id>` 哈希合并，但去重键仍有效。
- `arcade_bindings` 的群哈希若指向已删除的 OneBot 群号，匹配不到任何现存群身份，计数跳过（staging 快照 135/137）。这类绑定对新 bot 本已不可用。
- 生产快照可能没有 `openid_binding` 表：缺表按 0 行处理，不报错。
- `gallery_poll` 同一用户经两个适配器对同一图投过票的，迁移后合并为一行（保留最早），点赞用户集合不变。
- `arcade_last_actions` 的旧外部标识若已被旧 bot 删除，整行跳过，不影响机厅计数本身。
- 48 小时观察期内回滚时，新库窗口数据需人工按旧 schema 导出；脚本不提供反向迁移。
