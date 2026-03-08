# Mac 微信签到助手运行说明

## 1. 核心架构

- `src/wechat_checkin_assistant/agent.py`: 主轮询流程。
- `src/wechat_checkin_assistant/backends/applescript_backend.py`: AppleScript 自动化适配层。
- `src/wechat_checkin_assistant/rules.py`: 群名 + 关键词/正则匹配。
- `src/wechat_checkin_assistant/database.py`: SQLite 去重和状态持久化。
- `src/wechat_checkin_assistant/location/`: 定位 provider 抽象与 mock。
- `src/wechat_checkin_assistant/b_mode/`: B 版扩展骨架。

## 2. AppleScript 文件

- `scripts/snapshot_wechat.scpt`: 提取可见文本（AX 不稳定时可能返回空列表）。
- `scripts/open_target_group.scpt`: 打开微信搜索并切换到目标群。
- `scripts/notify_hit.scpt`: 系统通知 + 声音提醒。
- `scripts/get_main_wechat_window_bounds.scpt`: 定位微信主窗口区域。
- `scripts/ocr_text.swift`: 主窗口截图 OCR（AX 抓取失败时的 fallback）。
- `scripts/get_wechat_window_id.swift`: 获取微信主窗口 ID（用于后台窗口截图）。

如果微信升级导致元素树变化，优先调整 `snapshot_wechat.scpt` 与 `get_main_wechat_window_bounds.scpt`。

## 2.5 本地数据库抓取（并列通道）

- 新增模块：`src/wechat_checkin_assistant/backends/local_db_fetcher.py`
- 来源：`wechat-db-decrypt-macos` 的本地数据库解密/查询思路。
- 读取路径：
  - `decrypted/contact/contact.db`
  - `decrypted/session/session.db`
  - `decrypted/message/message_*.db`
- 在 `rules.yaml` 中可配置：
  - `db_capture_enabled`
  - `db_capture_preferred`
  - `db_auto_decrypt`
  - `db_decrypt_repo_dir`
  - `db_decrypted_dir`
  - `db_keys_file`
- `snapshot-debug --source db` 时不会走 UI 前台流程。
- 若本地未生成 `decrypted/`，DB 通道会降级返回空结果；可通过 `doctor` 或 `snapshot-debug` 的 `db_diagnostics` 查看原因。

## 3. 定位策略

- `off`: 不采集位置。
- `mock`: 返回配置中的测试坐标（可加随机抖动）。
- `command_bridge`: 仅占位接口，当前版本不执行外部虚拟定位流程。

## 4. B 模式（增强）

`feature_flags` 全部默认关闭。即使配置打开，当前只会记录日志占位，不会执行自动点击/预填。

## 5. 失败降级

- 微信未启动 / 脚本调用失败：当轮跳过，下轮继续。
- 消息匹配失败：不触发提醒。
- 去重命中：不重复提醒。
- AX 读取不到消息：自动降级到 OCR 抓取。
- Hammerspoon 不存在：自动回退到 A 版。

## 5.5 近 k 分钟签到 + 闹钟

- 规则引擎只会匹配 `sign_check_window_minutes`（默认 3 分钟）窗口内消息。
- 命中后会触发系统通知，并调用 `scripts/set_alarm_now.scpt`。
- 可通过 `alarm_mode` 配置动作：
  - `alarm`：立刻响铃（系统通知 + 声音）。
  - `reminder`：仅创建提醒事项。
  - `both`：同时执行以上两者。
  - `clock`：调用 `clock_shortcut_name` 指定的 macOS 快捷指令（可在 Clock App 中创建闹钟/启动计时器）。
- 名称统一为：`[微信群名]-签到`。
- `clock` 模式下，若快捷指令执行失败，会自动降级为本地即时响铃。

## 5.6 Pipeline 调度模式

- `pipeline_schedule.interval_mode`
  - `enabled: true` 时启用区间轮询模式。
  - `windows` 支持多个时间区间，格式 `HH:MM-HH:MM`。
  - 在每个区间内每隔 `k_minutes` 触发一次完整 pipeline。
- `pipeline_schedule.point_mode`
  - `enabled: true` 时启用定点查询模式。
  - `times` 支持多个定点，格式 `HH:MM`。
  - 对每个定点在 `-k/0/+k` 分钟各触发一次（总计三次）。
- 两个模式可同时开启；若在同一分钟同时命中多个调度，agent 只跑一次 `run_once`，并记录多个触发原因。
- 若两个模式都关闭，则回退到 `poll_interval_seconds` 按秒轮询。

## 6. 抓取调试

可用以下命令打印当前抓到的文本（用于排查关键词未命中）：

```bash
# UI 抓取
python -m wechat_checkin_assistant.main snapshot-debug \
  --group "新时代中国特色社会主义理论与实践" \
  --limit 30 \
  --source ui \
  --ocr-fallback-enabled

# 本地数据库抓取
python -m wechat_checkin_assistant.main snapshot-debug \
  --group "新时代中国特色社会主义理论与实践" \
  --limit 30 \
  --source db

# DB 通道独立调试
python -m wechat_checkin_assistant.main db-debug \
  --list-sessions \
  --sessions-limit 20 \
  --group "新时代中国特色社会主义理论与实践" \
  --limit 30

# DB 通道准备（尝试 key 扫描 + 解密）
python -m wechat_checkin_assistant.main db-prepare
```

后台抓取模式：
- `background_capture_enabled: true`：优先按微信窗口 ID 截图，不强制把微信切到前台。
- `switch_group_if_mismatch: false`：如果当前活跃会话不是目标群，直接跳过，不执行前台切群。
