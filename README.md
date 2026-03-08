# wechat-checkin-assistant

Mac 本地运行的微信签到助手框架：
- `方案 A` 可运行闭环：轮询监测、关键词匹配、去重防抖、提醒、自动切群。
- `方案 B` 扩展骨架：预留 Hammerspoon watcher/click/prefill 接口，默认关闭。
- 定位扩展：`off` / `mock` / `command_bridge`（占位接口）。

## 环境要求

- macOS 14+
- Python 3.10+
- WeChat for Mac
- 已授予 Terminal / Python / Script Editor 的 Accessibility 权限

## 用 conda 安装

```bash
conda env create -f environment.yml
conda activate wechat-checkin
pip install -e ".[dev]"
```

## 运行前配置

编辑：
- `config/rules.yaml`
- `config/location.yaml`

默认 `location.mode: off`。如需测试定位流可改为 `mock`。
默认 `ocr_fallback_enabled: true`，当 AX 抓不到聊天文本时会自动走窗口截图 OCR。
- `switch_group_if_mismatch: false`（当前配置）表示当前会话不匹配时不切群，避免前台干扰。
- `background_capture_enabled: true`（当前配置）优先走窗口级后台截图（不强制前台）。
- `sign_check_window_minutes: 3` 表示仅检查“近 k 分钟”内的签到消息（k 可配置）。
- `pipeline_schedule.interval_mode`：可配置一个或多个 `HH:MM-HH:MM` 时间区间，在区间内每隔 `k_minutes` 运行一次完整 pipeline。
- `pipeline_schedule.point_mode`：可配置一个或多个 `HH:MM` 定点，在 `-k/0/+k` 分钟各运行一次完整 pipeline（共三次）。
- 若任一 `pipeline_schedule` 模式启用，常驻 `run` 会按调度触发；若都关闭，继续按 `poll_interval_seconds` 高频轮询。
- `alarm_mode` 可选 `alarm` / `reminder` / `both`（默认）/ `clock`。
- `clock_shortcut_name` 指定 macOS 快捷指令名（仅 `alarm_mode: clock` 时使用）。
- `db_capture_enabled: true` 开启本地数据库抓取通道（与 OCR 并列）。
- `db_capture_preferred: true` 时优先 DB，失败后回退 UI；设为 `false` 时优先 UI，失败后回退 DB。
- `db_auto_decrypt: true` 可尝试自动调用 `wechat-db-decrypt-macos/decrypt_db.py` 解密（需要先有 `wechat_keys.json`）。
- DB 模式依赖 `wechat-db-decrypt-macos` 的解密结果；如果未解密会返回空列表并给出诊断信息。
- 若你要自动抽取 key，参考该仓库要求：`sqlcipher`、`lldb`、以及其文档中的系统限制（例如 SIP 状态）。
- 当检测到命中时，会触发系统通知，并按 `alarm_mode` 执行：
  - `alarm`：立刻响铃（系统通知 + 声音）。
  - `reminder`：仅创建提醒事项。
  - `both`：同时响铃并创建提醒事项。
  - `clock`：调用 macOS 快捷指令（`clock_shortcut_name`）在“时钟”App里执行闹钟逻辑。
  - 统一名称：`[微信群名]-签到`。

`clock` 模式说明：
- 建议在“快捷指令”里创建一个同名 shortcut（例如 `微信签到-时钟闹钟`），内部使用 Clock 动作（如创建闹钟或启动 1 秒计时器）。
- 若 shortcut 调用失败，助手会自动降级为本地即时响铃，避免漏提醒。

## 本地运行

环境体检：

```bash
python -m wechat_checkin_assistant.main doctor
```

单轮调试：

```bash
python -m wechat_checkin_assistant.main run --once
```

抓取调试（查看当前捕获到的文本）：

```bash
# UI 抓取（AX/OCR）
python -m wechat_checkin_assistant.main snapshot-debug \
  --group "新时代中国特色社会主义理论与实践" \
  --limit 30 \
  --source ui \
  --ocr-fallback-enabled

# 本地数据库抓取（不切前台）
python -m wechat_checkin_assistant.main snapshot-debug \
  --group "新时代中国特色社会主义理论与实践" \
  --limit 30 \
  --source db

# 自动模式（DB 与 UI 并列，默认 DB 优先）
python -m wechat_checkin_assistant.main snapshot-debug \
  --group "新时代中国特色社会主义理论与实践" \
  --limit 30 \
  --source auto \
  --ocr-fallback-enabled

# DB 通道独立诊断（会输出 DB runtime + sessions + 指定群消息）
python -m wechat_checkin_assistant.main db-debug \
  --list-sessions \
  --sessions-limit 20 \
  --group "新时代中国特色社会主义理论与实践" \
  --limit 30

# DB 通道准备（尝试 key 扫描 + 解密）
python -m wechat_checkin_assistant.main db-prepare
```

后台抓取模式（不主动切前台）建议配置：

```yaml
switch_group_if_mismatch: false
background_capture_enabled: true
db_capture_enabled: true
db_capture_preferred: true
```

按时间调度运行（示例）：

```yaml
pipeline_schedule:
  interval_mode:
    enabled: true
    k_minutes: 1
    windows:
      - "08:00-12:00"
      - "14:00-18:00"
  point_mode:
    enabled: true
    k_minutes: 1
    times:
      - "08:30"
      - "13:30"
```

常驻运行：

```bash
python -m wechat_checkin_assistant.main run
```

## 测试

```bash
pytest
```

## LaunchAgent（登录自启）

模板在 `launchd/com.example.wechat-checkin.plist`。

1. 检查模板中的路径是否与你本机一致（当前仓库模板已是 `/Users/lchen/...`）。
2. 复制到 `~/Library/LaunchAgents/com.example.wechat-checkin.plist`。
3. 加载：

```bash
launchctl load ~/Library/LaunchAgents/com.example.wechat-checkin.plist
```

4. 卸载：

```bash
launchctl unload ~/Library/LaunchAgents/com.example.wechat-checkin.plist
```

更多说明见 `docs/README.md`。
