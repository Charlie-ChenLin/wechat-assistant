# Mac 微信群“群签到助手”辅助提醒 / 半自动打开方案

## 1. 目标与边界

本文档给出一个基于 **Mac 本地自动化** 的实现方案，用于辅助完成以下流程：

1. 固定监测微信某个群聊；
2. 一旦发现与“群签到助手 / 签到 / 打卡”相关的消息，立即提醒；
3. 自动将微信切换到前台并打开目标群；
4. 在可行时，进一步尝试自动点击该消息卡片或打开详情页；
5. 在表单结构稳定、且可访问性足够好的前提下，辅助填入预设内容。

本方案**不包含**以下能力：

- 虚拟定位 / 伪造地理位置；
- 绕过小程序或活动方的真实性校验；
- 绕过平台限制、反作弊或身份校验。

之所以采用 Mac 端方案，是因为 macOS 官方提供了较完整的本地自动化能力，包括：

- 通过 **UI scripting / Accessibility** 控制其他应用界面；
- 通过 AppleScript 发系统通知；
- 通过命令行运行 Shortcuts；
- 通过 `launchd` 让用户级脚本常驻运行。

---

## 2. 总体思路

整体上建议分两期做：

### 方案 A：稳定提醒版

目标是：

- 稳定监测目标群是否出现签到类消息；
- 一旦命中，立刻提醒；
- 自动切换微信到目标群；
- 不强依赖小程序内部结构。

这是**最推荐先做**的版本，因为它依赖最少、最稳、维护成本最低。

### 方案 B：自动点开版

在方案 A 的基础上继续增强：

- 自动点击最新签到消息；
- 自动打开小程序/详情页；
- 如果页面结构足够稳定，则辅助填入固定字段；
- 最终建议保留“人工确认提交”。

这是增强版，功能更强，但更依赖微信当前版本的 UI 结构，因此更脆弱。Apple 官方文档也明确说明，并不是每个 Mac App 都有完整脚本接口，很多任务只能通过 GUI / UI scripting 来模拟完成。

---

## 3. 技术栈总览

### 3.1 方案 A 技术栈

- **Python 3**
  - 常驻守护逻辑
  - 规则匹配
  - 去重、防抖、日志
- **AppleScript / JXA**
  - 激活微信
  - 读取部分可见 UI 文本
  - 搜索并切换到目标群
  - 发系统通知
- **launchd**
  - 登录后自动启动守护进程
- **Shortcuts（可选）**
  - 强提醒链路，例如全屏弹窗、额外提示音、写入备忘等

Apple 官方支持：

- UI scripting 控制界面元素；
- `display notification` 发系统通知；
- `shortcuts run` 从命令行执行快捷指令；
- `launchd` 管理用户级常驻 agent。

### 3.2 方案 B 技术栈

- **Hammerspoon**
  - 监听应用、窗口、UI 变化
  - 通知、定时器、任务调用
  - Accessibility / AX 级别 UI 访问
- **Lua**
  - Hammerspoon 主逻辑
- **Python（可选）**
  - OCR fallback
  - 模板生成
  - 填表字段拼接
- **AppleScript（可选）**
  - 与部分现有脚本复用

Hammerspoon 本身就是面向 macOS 桌面自动化的 Lua 引擎，非常适合做本地桌面自动化增强层。

---

## 4. 架构设计

### 4.1 统一数据流

```text
微信消息出现
   ↓
守护进程/监听器发现变化
   ↓
提取可见文本 / 最近消息摘要
   ↓
规则匹配（群名 + 关键词 + 去重）
   ↓
命中
   ├─ 发提醒
   ├─ 自动切换到目标群
   └─ （增强版）尝试点击消息卡片 / 打开详情页 / 辅助填写
```

### 4.2 核心约束

整个系统最大的技术约束有两个：

1. **微信桌面端是否将目标消息和小程序卡片结构暴露给 Accessibility**
   - 如果暴露充分，则可以按元素定位；
   - 如果暴露不充分，则只能退化为模拟坐标点击或 OCR 辅助。

2. **微信版本更新会导致 UI 层级变化**
   - 聊天列表结构变动；
   - 搜索框位置变动；
   - 卡片元素树变动；
   - 小程序容器渲染方式变动。

因此系统设计必须遵循一个原则：

> **先做“文本监测 + 强提醒 + 自动切群”的稳方案，再做“自动点开 / 表单辅助”的增强方案。**

---

## 5. 方案 A：稳定提醒版（推荐先落地）

### 5.1 功能目标

- 固定监测一个指定微信群；
- 命中签到类消息后：
  - 系统通知；
  - 播放提醒；
  - 自动切到微信；
  - 自动打开该群；
- 避免重复提醒；
- 支持后台常驻。

### 5.2 推荐项目目录

```text
wechat-checkin-helper/
├── agent.py
├── rules.yaml
├── state.sqlite
├── requirements.txt
├── scripts/
│   ├── snapshot_wechat.scpt
│   ├── open_target_group.scpt
│   ├── notify_hit.scpt
│   └── activate_wechat.scpt
├── launchd/
│   └── com.example.wechat-checkin.plist
├── logs/
│   └── agent.log
└── docs/
    └── README.md
```

### 5.3 模块职责

#### `agent.py`

负责：

- 周期性轮询；
- 调用 AppleScript；
- 读取可见消息摘要；
- 规则匹配；
- 去重和防抖；
- 触发通知与切群；
- 记录日志。

#### `rules.yaml`

用于配置：

- 目标群名；
- 关键词；
- 正则规则；
- 防抖时间；
- 每次读取最近多少条消息；
- 通知强度。

示例：

```yaml
target_group: "开发者挑战日通知群"

keywords:
  - "群签到助手"
  - "签到"
  - "打卡"
  - "立即签到"
  - "开始签到"

dedupe_window_seconds: 180
poll_interval_seconds: 3
recent_message_limit: 5
```

#### `state.sqlite`

保存：

- 最近一次命中时间；
- 最近一次命中摘要；
- 最近一次打开群时间；
- 已处理消息哈希。

#### `snapshot_wechat.scpt`

负责从微信当前界面或聊天列表中提取少量**可见文本**。

#### `open_target_group.scpt`

负责：

- 激活微信；
- 打开搜索；
- 输入目标群名；
- 进入群聊。

#### `notify_hit.scpt`

负责：

- `display notification`；
- 可选触发声音；
- 可选附带提示文本。

### 5.4 轮询策略

建议每 **2–5 秒** 轮询一次，不建议太快。原因：

- 太快会增加 UI scripting 负担；
- 太快更容易受微信界面短暂卡顿影响；
- 你的核心需求是“尽快提醒”，2–5 秒已经足够实用。

建议逻辑：

1. 检查微信是否运行；
2. 若未运行，记录状态并等待下一轮；
3. 若运行，则尝试读取：
   - 当前群最近几条消息；
   - 或聊天列表中目标群最近摘要；
4. 对提取文本做正则匹配；
5. 若命中且未在防抖窗口中处理过，则：
   - 发通知；
   - 自动切换到目标群；
   - 记录状态。

### 5.5 识别策略

建议分成三层：

#### 第一层：群名过滤
先确认消息来源是否是目标群。

#### 第二层：关键词过滤
匹配以下关键词之一：

- 群签到助手
- 签到
- 打卡
- 立即签到
- 开始签到

#### 第三层：去重
使用以下组合去重：

- `message_digest_hash`
- `target_group`
- `hit_timestamp_rounded`
- 防抖时间窗

例如 180 秒内相同摘要不重复触发。

### 5.6 通知策略

建议做成三级：

#### Level 1：系统通知
最轻量，适合日常运行。

#### Level 2：系统通知 + 声音
适合你怕错过的时候。

#### Level 3：系统通知 + 声音 + Shortcuts 强提醒
你可以在快捷指令里自己定义额外动作，例如：

- 播放更明显提示音；
- 弹出对话框；
- 记录当前命中时间到备忘录；
- 打开特定说明文档。

### 5.7 `launchd` 常驻部署

建议用 **用户级 LaunchAgent**，放在：

```text
~/Library/LaunchAgents/com.example.wechat-checkin.plist
```

示例：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" 
 "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
  <dict>
    <key>Label</key>
    <string>com.example.wechat-checkin</string>

    <key>ProgramArguments</key>
    <array>
      <string>/usr/bin/python3</string>
      <string>/Users/yourname/wechat-checkin-helper/agent.py</string>
    </array>

    <key>RunAtLoad</key>
    <true/>

    <key>KeepAlive</key>
    <true/>

    <key>StandardOutPath</key>
    <string>/Users/yourname/wechat-checkin-helper/logs/stdout.log</string>

    <key>StandardErrorPath</key>
    <string>/Users/yourname/wechat-checkin-helper/logs/stderr.log</string>
  </dict>
</plist>
```

加载方式：

```bash
launchctl load ~/Library/LaunchAgents/com.example.wechat-checkin.plist
```

---

## 6. 方案 B：自动点开版（增强）

### 6.1 功能目标

在方案 A 的基础上增加：

- 自动点击命中的签到消息；
- 自动打开小程序详情；
- 自动聚焦输入区；
- 尝试填写预设信息；
- 最后停在“待确认提交”状态。

### 6.2 推荐项目目录

```text
wechat-checkin-auto/
├── .hammerspoon/
│   ├── init.lua
│   ├── wechat_watch.lua
│   ├── click_flow.lua
│   ├── ax_probe.lua
│   ├── clipboard_fill.lua
│   └── notify.lua
├── py/
│   ├── build_payload.py
│   ├── ocr_fallback.py
│   └── hash_message.py
├── config/
│   ├── target_group.json
│   ├── keyword_rules.json
│   ├── field_templates.json
│   └── screen_regions.json
└── logs/
    └── automation.log
```

### 6.3 为什么选 Hammerspoon

Hammerspoon 适合做增强版的原因在于，它本身就是面向 macOS 桌面自动化的运行时，支持：

- app watcher
- window watcher
- UI / AX element
- notification
- timer
- task / shell 调用

这比“单纯 Python + osascript 轮询”更适合做事件驱动型增强自动化。

### 6.4 工作流

#### 阶段 1：监测
Hammerspoon 监听微信是否成为前台应用、窗口是否变化、UI 是否刷新。

#### 阶段 2：判断
读取聊天区域的部分可见文本，匹配关键字。

#### 阶段 3：切群
若目标群不是当前会话，则先切到目标群。

#### 阶段 4：点开
尝试点击最新的命中消息卡片。

#### 阶段 5：辅助填写
如果页面结构稳定，则：

- 定位输入框；
- 填入固定模板；
- 或先将文本写入剪贴板，再粘贴。

#### 阶段 6：待确认
在“提交”前停住，交给你最终确认。

### 6.5 为什么不建议直接做“全自动提交”

原因有三点：

1. **小程序内部页面不一定暴露完整 AX 树**
2. **页面布局变化会导致点击错位**
3. **全自动提交的误操作成本更高**

因此最佳实践是：

> 自动完成 80% 的操作，但在最后一步保留人工确认。

### 6.6 字段填写建议

建议把待填写内容外置为模板配置，不写死在脚本里。

例如 `field_templates.json`：

```json
{
  "default": {
    "name": "张三",
    "remark": "已到场",
    "team": "A组"
  }
}
```

然后根据页面类型进行匹配填充：

- 如果只有一个文本框：直接拼接整体文本；
- 如果有多个字段：按字段名映射；
- 如果字段不可识别：退化为“聚焦输入框 + 粘贴整段模板”。

### 6.7 OCR fallback（可选）

若 AX 读取不到卡片文本，可考虑：

1. 截图指定区域；
2. OCR 识别文本；
3. 判断是否命中；
4. 根据预定义坐标区域点击。

但应注意：

- OCR 容错性受字体、缩放、主题影响较大；
- 坐标方案受窗口位置和分辨率影响较大；
- 因此 OCR 方案只建议作为 fallback，而不是主路径。

---

## 7. 权限与环境准备

### 7.1 必要权限

你需要给以下程序授予 **辅助功能（Accessibility）** 权限：

- Terminal
- iTerm2（如果你用它）
- Python 解释器
- Script Editor
- Hammerspoon（如果使用方案 B）

如果没有此权限，macOS 的 UI scripting 无法操作其他应用界面。

### 7.2 推荐运行环境

- macOS 最新稳定版
- 微信 Mac 客户端固定在一个你测试通过的版本
- Python 3.10+
- Hammerspoon 最新稳定版（仅方案 B）

### 7.3 微信使用约束

为了提高自动化稳定性，建议：

- 固定微信窗口尺寸；
- 固定微信显示比例；
- 关闭不必要的浮动侧边栏；
- 保持目标群名称唯一、明确；
- 避免频繁切换深浅色主题。

---

## 8. GitHub 可参考仓库

### 8.1 `x5iu/wemac`

这是目前最接近本项目参考方向的仓库。其 README 明确写明：它是一个基于 **AppleScript + Mac 微信客户端** 的简易微信机器人，说明“Mac 微信 + AppleScript RPA”路线是可行的。适合作为：

- 会话切换参考；
- AppleScript 调用微信的参考；
- 微信 GUI 自动化的结构参考。

仓库地址：

```text
https://github.com/x5iu/wemac
```

### 8.2 `Hammerspoon/hammerspoon`

如果你走增强版，它是最适合的本地自动化底座之一。其官方仓库直接说明 Hammerspoon 是一个将 macOS 系统能力桥接给 Lua 脚本的自动化工具。

仓库地址：

```text
https://github.com/Hammerspoon/hammerspoon
```

### 8.3 `raycast/script-commands`

这个仓库更适合作为“手动增强入口”参考。比如你可以做：

- `Open Latest Checkin`
- `Fill Checkin Template`
- `Acknowledge Alert`

仓库地址：

```text
https://github.com/raycast/script-commands
```

### 8.4 `MustangYM/WeChatExtension-ForMac`

这是一个较知名的 Mac 微信插件项目，适合了解“更深层微信扩展”这条路线的可能性。但它更像插件级改造思路，不一定适合作为本项目首选起点。

仓库地址：

```text
https://github.com/MustangYM/WeChatExtension-ForMac
```

---

## 9. 推荐迭代路线

### Phase 1：先打通提醒闭环

目标：

- 能轮询
- 能命中关键词
- 能系统提醒
- 能自动切到目标群

验收标准：

- 真有签到消息时，3 秒内提醒；
- 不误报太多；
- 不重复弹十几次。

### Phase 2：自动打开消息

目标：

- 命中后自动点击最新卡片；
- 能停在签到详情页。

验收标准：

- 真实场景下 80% 以上能点开正确消息；
- 出错时不乱点别的群或别的消息。

### Phase 3：表单辅助填写

目标：

- 识别固定字段；
- 预填模板；
- 停在提交前由你确认。

验收标准：

- 固定样本页面上能稳定完成预填；
- 页面稍变时能优雅降级为“只提醒 + 只打开”。

### Phase 4：可维护化

目标：

- 抽象配置文件；
- 提供日志查看；
- 提供调试模式；
- 提供坐标重标定工具。

---

## 10. 风险与失败模式

### 10.1 最常见风险

#### 微信更新导致 UI 结构变化

表现：

- 找不到搜索框；
- 找不到聊天列表；
- 找不到消息卡片；
- AX 元素路径失效。

缓解：

- 将选择器封装成单独模块；
- 提供 `debug dump` 功能；
- 固定微信版本。

#### 小程序页面 AX 不可读

表现：

- 进入详情页后无法读取字段；
- 无法稳定找到输入框。

缓解：

- 退化为剪贴板粘贴；
- 再退化为只打开页面不填写。

#### OCR 不稳定

表现：

- 识别错字；
- 主题变化后识别率下降；
- 缩放变化导致定位错位。

缓解：

- OCR 只作为 fallback；
- 不作为主路径。

### 10.2 设计原则

整个系统应始终满足：

> **失败时优雅降级，而不是误操作。**

优先级从高到低应是：

1. 及时提醒
2. 自动切群
3. 自动点开
4. 自动填表
5. 自动提交（不建议）

---

## 11. 最终推荐

如果现在开始做，我建议你按下面顺序推进：

### 推荐路线

1. 先做 **方案 A**
2. 用真实截图和真实群消息调试规则
3. 确认提醒和切群稳定后，再做 **方案 B**
4. 自动化只做到“打开 + 预填 + 等你确认”

### 原因

因为在这个场景里，真正高价值的是：

- 不漏签到；
- 看到提醒后能立刻跳到正确位置。

这一部分完全可以依靠 macOS 官方自动化能力实现，而且相对稳。更深一步的小程序自动化受微信和页面结构限制较大，应在拿到真实页面样本后再做。

---

## 12. 参考资料

### Apple 官方

- Mac Automation Scripting Guide — Automating the User Interface  
  `https://developer.apple.com/library/archive/documentation/LanguagesUtilities/Conceptual/MacAutomationScriptingGuide/AutomatetheUserInterface.html`

- Mac Automation Scripting Guide — Displaying Notifications  
  `https://developer.apple.com/library/archive/documentation/LanguagesUtilities/Conceptual/MacAutomationScriptingGuide/DisplayNotifications.html`

- Shortcuts User Guide for Mac — Run shortcuts from the command line  
  `https://support.apple.com/guide/shortcuts-mac/run-shortcuts-from-the-command-line-apd455c82f02/mac`

- Terminal User Guide — Script management with launchd  
  `https://support.apple.com/guide/terminal/script-management-with-launchd-apdc6c1077b-5d5d-4d35-9c19-60f2397b2369/mac`

### GitHub 仓库

- `x5iu/wemac`  
  `https://github.com/x5iu/wemac`

- `Hammerspoon/hammerspoon`  
  `https://github.com/Hammerspoon/hammerspoon`

- `raycast/script-commands`  
  `https://github.com/raycast/script-commands`

- `MustangYM/WeChatExtension-ForMac`  
  `https://github.com/MustangYM/WeChatExtension-ForMac`

---

## 13. 下一步可继续补充

如果后续继续扩展，建议优先补下面三类内容：

1. **方案 A 可运行骨架**
   - `agent.py`
   - `rules.yaml`
   - `snapshot_wechat.scpt`
   - `open_target_group.scpt`
   - `notify_hit.scpt`
   - `launchd plist`

2. **方案 B Hammerspoon 骨架**
   - `init.lua`
   - `wechat_watch.lua`
   - `click_flow.lua`

3. **调试与维护文档**
   - 如何查看 AX 元素
   - 如何做日志与防抖测试
   - 如何做坐标重标定
