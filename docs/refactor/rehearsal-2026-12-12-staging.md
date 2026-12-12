# staging 迁移演练 2026-12-12

源库为生产快照 `db_dxkuma_bot_20261212080000ez6ok.sql`（pg_dump custom 格式，18.7），恢复到本机 staging 集群 `127.0.0.1:55432/staging_old`；`staging_new` 为空的新 schema。旧 `hash_salt` 与 `token_encryption_key` 取自生产旧配置，新 Fernet key 用 staging 生成值，`client-id=dxkuma-staging`。

## 轮次

三轮，每轮先连续两次 dry-run 再正式跑：

| 轮 | dry-run 两次一致 | 正式跑 | ERROR |
| --- | --- | --- | --- |
| 1 | 是 | exit 0，`迁移完成` | 0 |
| 2 | 是 | exit 0，`迁移完成` | 0 |
| 3 | 是 | exit 0，`迁移完成` | 0 |

三轮逐表计数与跳过统计均一致。

## 结果

- users 7807 / user_bindings 7807（全部预置 `subject_ref`、`unbound`）/ identities 8202 全量保留。
- 群域：429 群保留 422（`groups.onebot_only=7`），group_identities 423，gallery_messages 774→149，随群过滤；7 局猜歌均在保留群。
- 令牌 102 条全部解密并重加密，抽样旧/新密钥回读明文一致，`token.decrypt_failed=0`。
- stars 167138、wordle_scores 63522、ranking 19178、behavior_logs 45869 等大表行数与源一致；所有序列等于 max(id)。
- `deduped:gallery_poll=0`（生产无同人双哈希重复）。

## 发现与边界

1. **哈希盐轮换**：`hash.unmatched=33819`（behavior_logs 33321、gallery_poll 498），集中在 2026-06～07，8 月起才匹配。生产约在 8 月前换过 `hash_salt`，旧盐已不可得。行为日志与旧点赞保留旧 hash（脚本原样写回），这部分用户不与新 `user:<id>` 哈希合并；点赞按去重键仍不会重复插入，只是同一人跨身份的旧记录可能各算一次。
2. `openid_binding` 表在生产快照中不存在（旧版本未部署），脚本按缺表处理，`openid_binding.resolved=0`。
3. `arcade_bindings` 仅 2/137 匹配：多数绑定指向已不存在的 OneBot 群号哈希，`arcade_bindings.unmatched=135`；`arcade_last_actions` 84→2。这些绑定迁移后本就无法被新机器人使用，跳过符合预期。
4. gallery_messages 149/774：625 条属于 OneBot-only 群；其点赞行仍保留（poll 无 group 外键），不影响保留内容。

## 读路径抽查（未起 bot）

对 `staging_new` 直接执行新 bot 读路径 SQL，全部命中：

- `identities` 平台已归一为 `qqapi`/`qq_client`，`qqapi` 反查用户可用。
- `user_bindings` 7807 条全部有 `subject_ref`。
- 图库去重查询 `count(distinct user_hash)` 正常；机厅 2 条绑定都能 join 到群；7 局猜歌都能 join 到群。
- 不存在没有 `qqapi` 身份的群。

## 结论

脚本在真实规模与真实脏数据上三轮稳定，计数、重加密、群过滤、序列回填可复现。剩余动作：起 staging 新 bot 做读路径与 `smoke.md` 相关项验证；本记录通过后更新 issue/冻结清单。
