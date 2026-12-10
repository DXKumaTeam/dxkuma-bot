# dxkuma-bot

面向舞萌DX玩家的 QQ 官方机器人：只依赖 QQ 官方适配器，以渲染图像与 QQ 原生组件呈现，玩家数据经 Lemonkuma 获取。

## Language

### 身份

**用户（User）**:
本项目内部维护的稳定身份实体，用自增主键标识。业务数据以用户为主键，不直接以平台账号标识为主键。
_Avoid_: 账号

**平台身份（Identity）**:
某个用户在某平台上的账号标识记录，挂在用户之下。目前只有 `qqapi` 一个平台，平台身份的值是 openid。
_Avoid_: 绑定关系

**openid**:
QQ 官方平台为「某个机器人应用 + 某个用户」生成的匿名字符串标识，不等于真实 QQ 号。同一自然人在不同 appid 下的 openid 不同。
_Avoid_: QQ 号

**群（Group）**:
本项目内部维护的稳定群实体，用自增主键标识，是用户在群维度上的镜像。玩法数据（队列、猜歌、图库记录）以群为外键。
_Avoid_: 群号、群组

**群身份（GroupIdentity）**:
某个群在某平台上的群标识记录，挂在群之下；目前平台恒为 `qqapi`，值是 group_openid。
_Avoid_: 群关联

**group_openid**:
QQ 官方平台为某个群生成的匿名字符串标识，与真实群号是两套编号。
_Avoid_: 群号

### 绑定与数据

**绑定（Binding）**:
把用户与 Lemonkuma 的一条上游授权（ProviderLink）关联起来，使机器人能以该用户身份读取其玩家数据。用 device_code 建立，用主体引用（Subject Ref）长期指代。
_Avoid_: 关联

**主体引用（Subject Ref）**:
`ref:sha256(client_id + ":" + 用户内部ID)`。Lemonkuma 用它指代用户，机器人不向对端暴露内部 ID 明文。
_Avoid_: external_id

**绑定标签（Binding Label）**:
授权同意页展示给用户的脱敏说明，来源是存量 QQ 号的脱敏串；没有存量 QQ 时缺省。

**被动窗口（Passive Window）**:
收到一条 QQ 消息后，机器人可对同一条消息被动回复的额度：C2C 60 分钟 4 条；群聊 60 分钟 5 条，机器人是群主/管理员时 50 条。超出后尝试主动消息，主动也不可用时丢弃。
_Avoid_: 会话窗口

### 呈现与交互

**场景（Scene）**:
消息来源的形态，只有 `群聊` 与 `C2C` 两种。能力差异由场景能力表表达。
_Avoid_: 会话

**场景能力（Scene Capability）**:
某功能在某场景可用的组件与降级规则的声明，例如「InputNotify 仅 C2C」「Card 群内未实机验证、降级 markdown」。

**命令注册表（Command Registry）**:
每个功能的声明：id、标题、文本别名、参数与错误文案、场景、触发方式、权限、按钮与目标模板。菜单、命令面板、文本兜底都由它生成。
_Avoid_: 命令表

**菜单（Menu）**:
由注册表生成的一页按钮集合，每个场景有独立根菜单，单页 ≤25 键，不翻页、无刷新。

**交互载荷（Interaction Payload）**:
按钮回调携带的签名上下文：版本、场景、菜单、参数、发起人、过期时间。服务端不存会话状态。

**呈现请求（Render Request）**:
机器人把模板名与结构化数据发给渲染服务换取图像字节（或 GIF）的调用。

**模板（Template）**:
渲染服务侧的页面或卡片。JSON 契约由渲染器仓的 OpenAPI 定义并随 `X-Schema-Version` 校验。

**摘要降级（Summary Fallback）**:
渲染失败或超时时，改用 markdown 关键字段摘要回复，并附稍后重试提示。
