# 冻结行为对照清单

基线：旧仓 `freeze/2026-12-10`（bundle SHA256 `745c74c3c39951069983a7b3176336dcd02e8e56e753d954412ed99519d58c1a`）。
用途：逐项确认新实现的**业务结果**与旧实现一致；呈现形态按新契约变化（右侧列）。验收后勾选。

## 跨域约定

- [x] 唤醒词 `迪拉熊` / `dlx` / `/` 保留；群内 @ 与前缀两路兼容
- [x] 每条错误都有本命令专属文案；参数错误给格式与示例
- [x] `at_sender` 语义保留：单聊/群聊回复默认指向发起人
- [x] 固定表情贴纸（block/struggle/bye/welcome 等）继续作为纯文本的错误/场景配图
- [x] gallery 每人限流与冷却保持不变
- [x] 行为日志埋点（user_hash、command_type、subcommand、full_message、log_time）保留
- [x] 权限：`is_admin`、bootstrap token 首管、`授权管理员` 行为不变
- [x] 命令面板由注册表生成，仅常用命令入面板

## common

### identity

- [x] `绑定`：无参，device 授权链接 + user_code 轮询；成功/过期 recall 码消息；已绑提示
- [x] `解绑`：调用撤销，清空 subject 状态
- [x] `认领管理员 <token>`：bootstrap 校验与消费不变
- [x] `授权管理员`（管理员）：@ 列表授权，文案保留
- [x] pending_bindings/pending_notices 数据保留（不作为主流程）

### info

- [x] `help/指令/帮助`：主菜单海报 + 场景根菜单
- [x] `指令大全`：常用指令按钮页，超出 25 项给文本格式
- [x] `plate/frame/icon` 与 `[cp]k`、`猜歌/开字母/kzm` 入口重定向保持
- [x] `put_menu` 命令面板改为注册表生成，连上时注册

### rank

- [x] `厨力榜/rank`：群内，5 行 markdown（不改渲染）

### star（已丢弃 UI，数据保留）

- [x] `查星星/星星明细` 不再注册；star_balances/actions/daily_bonuses 迁移留档

### user_setting

- [x] `setplate/setframe/seticon`：选择器模板图 + 分页 enter 按钮，选中后写 user_configs
- [x] 定数分析/代查开关：action 按钮切换并回显
- [x] `换源`：lxns/diving-fish 按钮 + 文案
- [x] `绑定落雪 <token>`：输入命令保留，需先完成 OAuth 绑定，成功后调 `/links/lxns/import` 标记导入令牌；无效/未绑/授权过期分别提示
- [x] 匹配失败/歧义贴纸与上限 25 不变

## gallery

### picture

- [x] `随机迪拉熊色图`：群内、限流、奖励数值（星星只记录不发放）
- [x] 呈现：单条 markdown 内嵌 gallery-caption 模板图（≤500px，含编号与点赞数）+ 点赞 action 按钮
- [x] 点赞去重、图片上传、gallery_poll 写入不变；互动回调 put_interaction（图片一律转存平台 qqbot-media，不可用时改独立媒体消息）

### poll

- [x] `gallery_like:` 语义由签名载荷承载、点赞去重、ack 不变

### video

- [x] `随机迪拉熊视频`：bvid_records 只读取，B 站标题/简介/封面
- [x] 群与 C2C 都用 Card(msg_type=8)，https 封面/链接或发送失败时降级 markdown+链接按钮
- [x] 链接按钮文案与失败降级保留

## interaction

### conversation

- [x] `xx迪拉熊`、`我喜欢你/wxhn`、`roll`、`cum`、绝赞、戳一戳：随机贴纸与文案保留

### repeater

- [x] 第三人同文 90% 复读；归一化规则不变

### xcrease

- [x] 入群/退群/加机器人的欢迎与告别：静态图 + markdown，提及保留；已知昵称时写入文案

## maimai

### bests

- [x] 全部 tag 变体（b50/ani/fit/xx/ra/ap/fc/cf/co/fd/sd/all/rr/ll/sun/suo 等）命令与参数语义不变；rr/ll 是“理论（理論/riron、lǐlùn）”的缩写，页面显示为“理论值50”
- [x] bests tag 统一为 `riron`（仅命名对齐；渲染器不按该 tag 分支，只读 anime/common/coop/level_seg 等）
- [x] tag 按钮页；星星/rating 数值文本参数
- [x] 目标解析（排除自己 @、代查开关）、未绑定提示、masking 错误文案
- [x] 呈现：bests 模板；coop/steal 第二玩家按 subject 获取
- [x] 渲染失败走摘要降级

### check

- [x] `科技含量/tech`：进度 markdown，结果 check-report 模板；scipy 校验算法不变

### list

- [x] 全部 list/表/表格 tag 与 page 参数语义不变；页码 ≤25 时按钮，超出给格式
- [x] 呈现：score-list 模板分页图

### music

- [x] `chartinfo`、`rand/随歌`、`mai什么`、`rec/info`、`achv`、`req/点歌`、`alias_search`
- [x] 呈现：chart-sheet/record-sheet/theory-sheet；点歌链接按钮
- [x] 别名 04:00 定时拉取与缓存不变

### queue

- [x] `注册/绑定/解绑机厅`、`搜索机厅`、`添加/删除别名` 文案与校验不变（group_hash 迁移后重算）
- [x] 状态：queue-panel 模板 + `计数+1/计数-1` action 按钮；`jr`/`3人`/`ck`/`查卡` 裸文本保留
- [x] 上次操作、别名建议、群体绑定语义不变

### uptime

- [x] `舞萌在线/up`：状态文本 + uptime-chart；数据源 mai.chongxi.us 不变；无刷新按钮

### wordle

- [x] 开始/结束/跳过/提示/封面/音乐/排行/个人排名 全命令；开始按钮化
- [x] 盘面 wordle-board、排行 wordle-rank；开字母 `开X`、裸猜词、单字符与拉丁字母解析不变
- [x] 语音片段 AMR 8k、封面 cover-crop、局锁与群退清理不变

## maintenance（不迁）

- [ ] ping / statistics / storm_guard / except_log / bvid_manage / group_cleanup / mark_read：确认无新实现，数据或能力由替代覆盖（bvid 表只读、词锁由领域层清理）

## 数据迁移

- [ ] 用户域全表（users/identities/user_configs/bootstrap_tokens/pending_*/behavior_logs/star*/aliases/bvid_records/ranking_records）——`scripts/migrate_legacy.py`
- [ ] 群域仅迁有 `qqapi` GroupIdentity 的群（wordle/gallery/arcade 相关，group_hash 重算）
- [ ] openid_binding 旧表并入 identities；legacy_qq_id 作 binding_label 来源
- [ ] Fernet 密文用原密钥解密、新密钥重加密；hash_salt 保留
- [ ] gallery 文件、cache 资源随部署迁移
