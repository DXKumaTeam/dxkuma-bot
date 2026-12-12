# 生产切换 Runbook

窗口：白天低峰，全程双人（操作、核对）。回滚由人工判断（任一项 smoke 失败或数据核对异常即可触发）。

## 前置闸门（缺一不可）

- [ ] staging 全量演练 ≥3 次，逐表计数与抽样字段一致
- [ ] 沙箱 smoke 全表（26 项）全绿（list 见 `smoke.md`）
- [ ] `freeze/2026-12-10` bundle 已上传私有对象存储，SHA256 已记录并复核
- [ ] 新 bot 镜像、renderer 镜像、模板仓版本已固定并预拉取
- [ ] 生产 appid 凭证与 Lemonkuma client 凭证就位
- [ ] 旧 bot 停写命令、旧库快照命令就绪

## 时间线

1. 公告维护开始，确认旧 bot 进程与写入任务（定时别名拉取）停止。
2. 旧库最终快照（`pg_dump`），记录大小与校验和。
3. 先以 `--dry-run` 连续跑两次核对计数一致，再运行迁移脚本（正式模式，结尾自动回填序列），输出各表计数与跳过项。命令与判定见 `migration.md`。
4. 核对：users/identities/user_configs/star/gallery/queue 行数与抽样；跳过项仅限 OneBot-only 群。
5. 以生产 appid 启动新 bot；确认 renderer/lemonkuma 健康。
6. 跑 `smoke.md` 全表。
7. 全绿后进入 48 小时观察；旧库保留只读，旧部署保留可复启。

## 回滚（任一项失败）

1. 停新 bot，重新启用旧快照库。
2. 启旧 bot，确认旧群可用。
3. 把窗口内新库写入导出，按旧 schema 回灌（人工脚本：users/identities/user_configs/star/wordle 相关）。
4. 记录失败项与原因，回到 staging。

## 观察期后

- 48 小时全绿：删除旧仓库与旧部署，bundle 长期保留。
- 观察期发现问题的处理走同一回滚路径，不热修生产新库。
