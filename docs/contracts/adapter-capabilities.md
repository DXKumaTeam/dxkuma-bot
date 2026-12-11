# 适配器能力盘点

固定适配器提交：`e271e46862efd7b6c7ec8899d66f72a3bf7fb02e`。本文件记录继续可用的
官方 QQ 能力、约束与采用状态，避免重复调研。新增能力优先复用适配器已有接口，不要
在业务层拼 HTTP。

## 已采用

| 能力                     | 接口 / 字段                                                                       | 约束                                                                                                      | 落地                                               |
| ------------------------ | --------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- | -------------------------------------------------- |
| 互动回调被动回复         | `INTERACTION_CREATE` + `event_id`                                                 | 每个互动事件一次；先 `put_interaction` ack                                                                | `core` 互动路由                                    |
| 加机器人/加好友被动回复  | `GROUP_ADD_ROBOT`、`FRIEND_ADD` + `event_id`                                      | 事件有效期内                                                                                              | `xcrease`                                          |
| 语法高亮/内联图 markdown | `msg_type=2`，`![说明 #宽px #高px](url)`                                          | content 与 text 互斥；图片 URL 会被平台转存                                                               | 所有渲染/贴纸消息                                  |
| 平台素材图片             | `upload_media_image` → `qqbot-media://`                                           | 10MB，png/jpeg/gif/webp，全机器人 100 张，最后引用后 90 天滑动过期；`USE_PLATFORM_MEDIA=false` 可整体关闭，改用独立媒体消息 | `nonebot/media.py`                                 |
| 图文卡片                 | `msg_type=8`，`MessageCard(type=tuwen)`                                           | title ≤50、description ≤200、url/pic_url 必须 https ≤1024                                                 | `gallery_video`，群与 C2C                          |
| 键盘回调按钮             | `action.type=1`、`id`/`data`、指定用户 permission                                 | 每行 ≤5、总 ≤25、label ≤10                                                                                | `send.action_button`                               |
| 二次确认                 | `action.modal`                                                                    | content ≤40 字符且不能含 URL；确认/取消文案 ≤4                                                            | 猜歌“结束”                                         |
| 按钮置灰（互斥）         | `button.group_id`                                                                 | 仅 `action.type=1` 生效，同组点一个后其余变灰                                                             | `send.action_button(mutex=...)`                    |
| 点击后文案/样式          | `visited_label`、`style` 0/1/3/4                                                  | label 与 visited_label 各 ≤10                                                                             | `send.action_button`                               |
| 指令按钮                 | `action.type=2`、`enter`                                                          | `enter` 仅 C2C；群内输入框插入 @bot data                                                                  | `send.enter_button`                                |
| 引用回复                 | `message_reference`                                                               | `REFIDX_*` 来自入站 `message_scene.ext` 或发送响应 `ext_info`                                             | 适配器 `send()` 自动带上                           |
| 输入中状态               | `msg_type=6`、`InputNotify`                                                       | 仅 C2C，1–60 秒，独占一条消息                                                                             | 慢渲染前 `notify_typing`                           |
| 被动额度                 | `msg_id` + `msg_seq`                                                              | 群 60 分钟 5 次，机器人是群主/管理员时 50 次；C2C 60 分钟 4 次                                            | `SendContext` 默认 4/5，管理员 50                  |
| 主动兜底                 | 不带 `msg_id`/`event_id` 发送                                                     | 需 `allow_proactive_msg`；受主动频控                                                                      | 超额/通知事件无 `event_id` 时                      |
| 配额与角色查询           | `get_group_bot_state`                                                             | 返回 `member_role`、`allow_proactive_msg`、`recv_msg_setting`                                             | 超额时按需查询并缓存 10 分钟                       |
| 用户昵称/头像            | 入站 `author.username`/`member_nickname`/`avatar`，uninfo 同时映射 `session.user` | 群内优先 `member_nickname`；C2C `username` 可能为空；头像由 qlogo 按 openid 生成                          | `build_ctx` 持久化到 `users`，菜单问候与进出群文案 |
| 2 分钟撤回               | `delete_group_message` / `delete_c2c_message`                                     | 平台限制                                                                                                  | `SendContext.recall`                               |

## 可用未采用

| 能力             | 接口 / 事件                                                   | 约束                                                        | 适合场景             |
| ---------------- | ------------------------------------------------------------- | ----------------------------------------------------------- | -------------------- |
| 群资料           | `get_group_info`                                              | 返回群名、人数、标签                                        | 欢迎语、设置页标题   |
| 群成员分页       | `get_group_members` / `get_group_member`                      | 分页                                                        | 成员榜、绑定巡检     |
| 禁言/解禁        | `set_group_members_mute`                                      | 机器人需管理员                                              | 刷屏处置             |
| 踢人             | `batch_remove_group_members`                                  | 同上                                                        | 广告清理             |
| 机器人黑名单     | `get/post_group_member_blacklist`                             | 机器人维度                                                  | 长期骚扰用户         |
| 入群申请         | `GROUP_JOIN_REQUEST` + `approval_join_request`                | 机器人需管理员                                              | 自动审批/入群问答    |
| 入群策略         | `*_join_approval_strategy*`                                   | 策略数量与名单有上限                                        | 群主自助配置         |
| 群消息接收开关   | `GROUP_MSG_RECEIVE` / `GROUP_MSG_REJECT` + `recv_msg_setting` | 事件可 `event_id` 被动回复                                  | 开关提示、频率自适应 |
| C2C 消息接收开关 | `C2C_MSG_RECEIVE` / `C2CMsgRejectEvent`                       | 同上                                                        | 主动消息可用性提示   |
| 互动召回         | `is_wakeup=true`                                              | 每用户每 30 天 4 个周期各 1 条，与 `msg_id`/`event_id` 互斥 | 回流提醒             |
| 流式消息         | `post_stream_messages`                                        | 仅 C2C，markdown/text 分片                                  | 长文本实时输出       |
| 分享链接         | `generate_url_link`                                           | `callback_data` ≤32                                         | 拉新/分享资料页      |
| 频道能力         | 反应、置顶、日程、帖子、角色                                  | 仅频道/DMS，当前机器人不服务频道                            | 未来扩展             |
| 订阅消息         | `SUBSCRIBE_MESSAGE_STATUS`、模板消息                          | 需模板审核                                                  | 定时提醒             |

## 固有限制

- 群消息的 `mention_user`/表情只在 markdown 中渲染；媒体消息（`msg_type=7`）与
  markdown/键盘不能同条发送，因此统一把图片内联进 markdown。
- 固定提交允许 `card` 与 `keyboard` 同发；卡片键盘已启用，旧的限制解除。
- 群卡片官方字段表与示例仍自相矛盾（见适配器 README），需实机 smoke；失败已降级
  markdown+链接。
- 主动消息频控：群 1 天 1000 条、单群 20 qpm；未认证机器人 30 qpm。
- 素材上传是 prepare/PUT/complete 三段式，唯一图片过多时会挤占 100 张上限；缓存
  只保留 64 张并淘汰最旧。
- `qqbot-media://` 只有 QQ 客户端能解析；要把图片交给渲染服务拉取时（如
  gallery-caption 的 `thumbnailUrl`）改用 data URI，消息内联仍走平台素材。

## 升级固定提交时的检查点

1. 当前提交 `get_group_bot_state` 仍用 `group_id=`；若新提交改名 `group_openid=`，
   同步修改 `send.py`。
2. `Action` 已把 `permission`、`unsupport_tips` 设为必填；所有按钮必须继续带上
   `UNSUPPORT_TIPS` 与权限。
3. `MediaImageContentType` 已从适配器导入，不要恢复本地别名。
