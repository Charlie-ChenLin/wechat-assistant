# Mac 微信签到助手技术说明

## 1. 核心模块

- `src/wechat_checkin_assistant/agent.py`：主调度与单轮执行入口。
- `src/wechat_checkin_assistant/config.py`：统一配置读取（`config/unified.yaml`）与占位配置转发。
- `src/wechat_checkin_assistant/rules.py`：群名、关键词、正则、时间窗口匹配。
- `src/wechat_checkin_assistant/database.py`：SQLite 去重与状态持久化。
- `src/wechat_checkin_assistant/backends/applescript_backend.py`：UI 抓取、OCR 回退、通知与动作。
- `src/wechat_checkin_assistant/backends/local_db_fetcher.py`：本地 DB 抓取与解密触发。
- `src/wechat_checkin_assistant/location/`：定位 provider（`off`/`mock`/`command_bridge`）。
- `src/wechat_checkin_assistant/b_mode/`：B 模式骨架（watcher/click/prefill）。

## 2. 默认 Pipeline（技术视图）

默认配置下，每次触发按以下顺序执行：

1. 调度触发
- 默认开启 `pipeline_schedule.interval_mode`：`08:00-22:00`，每 3 分钟触发一次。
- `point_mode` 默认关闭；若开启则在 `-k/0/+k` 三个时点触发。

2. 抓取层
- 默认 `db_capture_enabled: true` 且 `db_capture_preferred: true`。
- 先尝试 DB 通道；DB 不可用或无结果时再回退 UI（AX/OCR）。

3. 规则层
- 只看近 `sign_check_window_minutes`（默认 3 分钟）消息。
- 按 `keywords` + `regex_patterns` 判定命中。

4. 去重层
- 通过 `dedupe_window_seconds` 防止重复提醒。

5. 动作层
- 先发通知，再按 `alarm_mode` 执行 `alarm/reminder/both/clock`。

## 3. AppleScript 与脚本文件

- `scripts/snapshot_wechat.scpt`：AX 文本抓取。
- `scripts/open_target_group.scpt`：激活微信并切换到目标群。
- `scripts/notify_hit.scpt`：系统通知与声音提醒。
- `scripts/set_alarm_now.scpt`：提醒/闹钟动作。
- `scripts/get_main_wechat_window_bounds.scpt`：定位微信主窗口。
- `scripts/get_wechat_window_id.swift`：获取微信窗口 ID（后台截图用）。
- `scripts/ocr_text.swift`：OCR 回退链路。
- `scripts/warmup_wechat_sessions.scpt`：自动遍历会话，替代手工点会话做 DB key 预热。

## 4. DB 通道说明（默认优先）

### 4.1 关键配置

在 `config/unified.yaml -> rules` 中：

- `db_capture_enabled`
- `db_capture_preferred`
- `db_auto_decrypt`
- `db_decrypt_repo_dir`
- `db_decrypted_dir`
- `db_keys_file`

路径解析规则：

- `db_decrypt_repo_dir` 默认：`wechat-db-decrypt-macos`
- `db_decrypted_dir` 为空时：`<repo>/decrypted`
- `db_keys_file` 为空时：`<repo>/wechat_keys.json`

### 4.2 key 与解密准备

常用命令：

```bash
# 预热会话（会临时激活微信前台）
python -m wechat_checkin_assistant.main db-key-warmup --steps 80 --dwell-seconds 0.25

# 准备 DB（默认: warmup + key_scan + decrypt）
python -m wechat_checkin_assistant.main db-prepare
```

说明：

- `db-prepare` 仅在 key 文件缺失时触发 key 扫描。
- key 扫描依赖 `find_key_memscan.py`，可能受 SIP / 调试附加权限限制。
- 若无法自动扫描，可手动提供 `wechat_keys.json` 并设置 `db_keys_file`。

### 4.3 DB 抓取验证

```bash
python -m wechat_checkin_assistant.main db-debug \
  --list-sessions \
  --sessions-limit 30 \
  --group "你的群名" \
  --limit 30

python -m wechat_checkin_assistant.main snapshot-debug \
  --group "你的群名" \
  --limit 30 \
  --source db
```

## 5. 调度与动作策略

- `interval_mode`：一个或多个时间区间内每隔 `k_minutes` 运行一次。
- `point_mode`：每个定点运行三次（`-k/0/+k`）。
- 两模式都关闭时，回退 `poll_interval_seconds` 秒级轮询。

动作模式：

- `alarm`：本地立即响铃（通知 + 声音）。
- `reminder`：仅创建提醒事项。
- `both`：两者同时执行（默认）。
- `clock`：调用 `shortcuts run <clock_shortcut_name>`，失败时回退为本地响铃。

## 6. 失败降级行为

- 微信未运行 / 脚本失败：本轮跳过，下轮继续。
- 群名不匹配 / 规则不命中：不触发动作。
- 去重命中：不重复提醒。
- AX 读取失败：自动走 OCR 回退。
- 未安装 Hammerspoon：B 模式相关流程自动降级。

## 7. 常用诊断命令

```bash
# 环境与脚本检查
python -m wechat_checkin_assistant.main doctor

# UI/DB/AUTO 抓取调试
python -m wechat_checkin_assistant.main snapshot-debug --group "你的群名" --source ui --limit 30 --ocr-fallback-enabled
python -m wechat_checkin_assistant.main snapshot-debug --group "你的群名" --source db --limit 30
python -m wechat_checkin_assistant.main snapshot-debug --group "你的群名" --source auto --limit 30 --ocr-fallback-enabled

# 单轮执行
python -m wechat_checkin_assistant.main run --once
```
