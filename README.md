# wechat-checkin-assistant

Mac 本地运行版微信签到助手。  
本项目聚焦「本地可控、可调度、可回退」，默认不依赖云端服务。

## 1. 主要功能（用户视角）

这个项目的目标是：在你不盯着微信界面的情况下，自动发现指定群里的“签到”消息并立刻提醒。

1. 自动检查指定群聊里的签到消息
- 你只需要配置目标群名和关键词。
- 每次只检查近 `k` 分钟消息（默认 3 分钟），降低旧消息误报。

2. 默认 DB 优先抓取，尽量减少切屏
- 默认先走本地数据库通道（`db_capture_enabled: true` 且 `db_capture_preferred: true`）。
- DB 暂时不可用时，自动回退到 UI 抓取（AX/OCR）。

3. 命中后立即提醒
- 支持 `alarm`、`reminder`、`both`、`clock` 四种模式。
- 默认 `both`：响铃 + 提醒事项同时触发。

4. 可配置触发频率
- 默认 `interval_mode`：在 `08:00-22:00` 内每 3 分钟跑一轮完整 pipeline。
- 支持 `point_mode`：每个定点在 `-k/0/+k` 分钟各触发一次。

5. 支持常驻后台运行
- `run --once`：单轮测试。
- `run`：前台常驻。
- `LaunchAgent`：登录自启后台常驻。

### 1.1 默认完整 Pipeline（每次触发的步骤）

1. 调度器判断当前时间是否触发（默认 interval，`k=3`）。
2. 抓取器读取目标群最近消息（默认 DB 优先，必要时回退 UI/OCR）。
3. 规则引擎检查近 `sign_check_window_minutes` 是否命中关键词/正则。
4. 去重层检查是否在 `dedupe_window_seconds` 内已经提醒过。
5. 动作层发送通知，并按 `alarm_mode` 执行闹钟/提醒。

### 1.2 用户最短使用路径

1. 改 `config/unified.yaml` 里的 `target_group`、`keywords`。
2. 运行 `doctor` 和 `snapshot-debug --source db`，确认 DB 通道可读。
3. 运行 `run --once` 看单轮是否按预期触发。
4. 使用 `run` 或 LaunchAgent 常驻运行。

## 2. 新用户在自己 Mac 上的部署指南（从零开始，默认 DB 通道）

### 2.1 前置要求

- macOS 14+（建议 15+）。
- 已安装并登录 WeChat for Mac。
- 已安装 Conda（Miniconda / Anaconda）。
- 已安装 Homebrew。

安装依赖：

```bash
brew install sqlcipher llvm
xcode-select --install
```

说明：
- 本项目默认 DB 通道优先，`sqlcipher` 用于数据库解密。
- `db-prepare` 的自动 key 扫描依赖 `lldb` 附加微信进程，在某些系统策略下可能受限（常见是 SIP 未关闭）。
- 如果你不希望关闭 SIP，可以走“手动提供 key 文件”流程（见 2.6）。

### 2.2 拉取代码

```bash
git clone git@github.com:Charlie-ChenLin/wechat-assistant.git
cd wechat-checkin-assistant
```

### 2.3 创建环境（独立 conda 环境）

推荐：

```bash
bash scripts/create_conda_env.sh
```

手动：

```bash
conda env create -f environment.yml
conda activate wechat-checkin
pip install -e ".[dev]"
```

### 2.4 系统授权（必须）

在 macOS「系统设置 -> 隐私与安全性」中，为你运行命令的终端（Terminal / iTerm / VSCode）授予：

1. 辅助功能（Accessibility）
2. 屏幕录制（Screen Recording）
3. 自动化（Automation）
4. 完全磁盘访问（Full Disk Access，推荐）

### 2.5 配置项目（统一配置文件）

统一参数文件是 `config/unified.yaml`，`config/rules.yaml` 与 `config/location.yaml` 只是占位转发文件。

你至少要改这些字段：

```yaml
rules:
  target_group: "你的目标群聊名"
  keywords: ["签到", "打卡"]
  sign_check_window_minutes: 3

  # 默认 DB 优先
  db_capture_enabled: true
  db_capture_preferred: true
  db_auto_decrypt: true
  db_decrypt_repo_dir: "wechat-db-decrypt-macos"
  db_decrypted_dir: ""
  db_keys_file: ""

  # 默认调度：interval mode, k=3
  pipeline_schedule:
    interval_mode:
      enabled: true
      k_minutes: 3
      windows: ["08:00-22:00"]
    point_mode:
      enabled: false
      k_minutes: 3
      times: []
```

`point_mode` 单独用法示例：

```yaml
pipeline_schedule:
  interval_mode:
    enabled: false
    k_minutes: 3
    windows: []
  point_mode:
    enabled: true
    k_minutes: 3
    times: ["08:30", "13:30"]
```

### 2.6 DB key 获取与配置（重点）

先明确：这里的 key 是微信本地 SQLCipher 数据库解密 key，默认读取路径是：

- `wechat-db-decrypt-macos/wechat_keys.json`

方式 A（你已经有 key 文件）：

1. 把 key 文件放到任意路径（推荐放在 `wechat-db-decrypt-macos/wechat_keys.json`）。
2. 在 `config/unified.yaml` 里设置：
- `db_keys_file: ""` 表示使用默认路径（repo 下 `wechat_keys.json`）。
- 如果你放在其他位置，填写绝对路径，例如 `/ABS/PATH/wechat_keys.json`。
3. 执行 `db-prepare --skip-key-scan` 直接尝试解密。

方式 B（自动扫描 key）：

1. 保持微信已登录并在前台可操作。
2. 先执行会话预热（替代手工逐个点会话）：
```bash
python -m wechat_checkin_assistant.main db-key-warmup \
  --steps 80 \
  --dwell-seconds 0.25
```
3. 执行自动准备（默认会尝试 key 扫描 + 解密）：
```bash
python -m wechat_checkin_assistant.main db-prepare
```
4. 检查是否生成：
- `wechat-db-decrypt-macos/wechat_keys.json`
- `wechat-db-decrypt-macos/decrypted/message/message_*.db`

说明：
- `db-prepare` 在 key 文件不存在时，默认先做一次 session warmup，再做 `find_key_memscan.py` 扫描和解密。
- 若 key 扫描失败，通常是权限/SIP/调试附加限制；这时请回到方式 A，手动提供 key 文件。

### 2.7 这些“本机信息”怎么获取（配置和 LaunchAgent 会用到）

1. 项目绝对路径：
```bash
pwd
```

2. 当前 conda 环境的 Python 路径：
```bash
which python
python -c "import sys; print(sys.executable)"
```

3. 命令行入口路径（用于 LaunchAgent，可选）：
```bash
which wechat-checkin-agent
```

4. 目标群聊名（`target_group`）：
- 在微信中打开目标群，复制窗口顶部群名，保证完全一致。
- 或先列出 DB 会话名辅助确认：
```bash
python -m wechat_checkin_assistant.main db-debug --list-sessions --sessions-limit 50
```

5. 快捷指令名（`alarm_mode: clock` 时）：
```bash
shortcuts list
```

6. DB 路径是否就绪：
```bash
ls -la wechat-db-decrypt-macos
ls -la wechat-db-decrypt-macos/decrypted/message
```

### 2.8 验证完整链路

1. 环境体检：
```bash
python -m wechat_checkin_assistant.main doctor
```

2. 验证 DB 抓取：
```bash
python -m wechat_checkin_assistant.main snapshot-debug \
  --group "你的群名" \
  --limit 30 \
  --source db
```

3. 单轮执行：
```bash
python -m wechat_checkin_assistant.main run --once
```

### 2.9 常驻运行与 LaunchAgent

前台常驻：

```bash
python -m wechat_checkin_assistant.main run
```

登录自启模板：`launchd/com.example.wechat-checkin.plist`

你需要把模板中的路径替换为自己机器上的实际值：
- Python/可执行命令路径
- 项目目录下的 `config` / `scripts` / `data` / `logs` 路径

安装与加载：

```bash
cp launchd/com.example.wechat-checkin.plist ~/Library/LaunchAgents/com.example.wechat-checkin.plist
launchctl load ~/Library/LaunchAgents/com.example.wechat-checkin.plist
```

卸载：

```bash
launchctl unload ~/Library/LaunchAgents/com.example.wechat-checkin.plist
```

## 3. 常用命令清单

```bash
# 运行体检
python -m wechat_checkin_assistant.main doctor

# 单轮运行
python -m wechat_checkin_assistant.main run --once

# 常驻运行
python -m wechat_checkin_assistant.main run

# 抓取调试（UI/DB/AUTO）
python -m wechat_checkin_assistant.main snapshot-debug --group "你的群名" --source ui --limit 30 --ocr-fallback-enabled
python -m wechat_checkin_assistant.main snapshot-debug --group "你的群名" --source db --limit 30
python -m wechat_checkin_assistant.main snapshot-debug --group "你的群名" --source auto --limit 30 --ocr-fallback-enabled

# DB 诊断/准备
python -m wechat_checkin_assistant.main db-key-warmup --steps 80 --dwell-seconds 0.25
python -m wechat_checkin_assistant.main db-debug --list-sessions --sessions-limit 20 --group "你的群名" --limit 30
python -m wechat_checkin_assistant.main db-prepare
```

## 4. 常见问题

1. 明明有消息却不触发
- 检查 `target_group` 是否完全匹配。
- 检查 `keywords` / `regex_patterns`。
- 检查消息是否在 `sign_check_window_minutes` 内。
- 用 `snapshot-debug` 先确认“实际抓到的文本”。

2. 提醒触发但没听到声音
- 检查系统静音与输出设备。
- `alarm_mode: reminder` 本来就不响铃。
- 若你用 `clock`，确认快捷指令本身会发声。

3. DB 通道抓不到数据
- 先跑 `doctor` / `db-debug` 看 `message_db_ready`。
- 确认 key、解密目录和权限是否正常。
- 必要时执行 `db-prepare`。

4. 不希望切到微信前台
- 建议：`switch_group_if_mismatch: false` + `db_capture_enabled: true` + `db_capture_preferred: true`。

## 5. 测试

```bash
pytest
```

更多实现细节见 [docs/README.md](docs/README.md)。
