# 冻结、bundle 归档、观察 48 小时后删除旧仓

**Status**: accepted

旧仓 `freeze/2026-12-10` tag 对应提交是迁移基线；行为清单 `docs/refactor/frozen-behavior.md` 逐项验收。切换前生成 `git bundle --all`，记录 SHA256 并上传私有对象存储长期保存。生产绿 48 小时后删除旧仓库与旧部署。

原因：用户选择删旧仓；bundle 是历史、tag 与 ADR 的唯一载体，必须先不可变归档。48 小时覆盖一个完整工作日与一次夜间批任务。
