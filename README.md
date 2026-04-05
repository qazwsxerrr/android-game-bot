# Android Game Bot

## 开发进度说明

更新时间：2026-04-04

## 1. 项目目标

当前项目目标是基于以下环境，逐步搭建一个可维护的安卓手游自动化工程：

- Windows
- Android Emulator
- `adb`
- Python
- `uiautomator2`

当前阶段重点不是完整游戏逻辑，而是先把可运行的自动化底座、页面进入链路、基础页面识别和部分战斗闭环做扎实。

---

## 2. 当前完成情况总览

### 2.1 已完成的底层工程

- 已完成最小可用项目骨架
- 已完成统一日志输出
- 已完成设备连接、截图、点击、滑动、返回等基础能力封装
- 已完成 APK 安装、应用启动、页面截图、UI dump 保存
- 已完成基础页面识别框架
- 已完成部分游戏流程动作封装

### 2.2 已完成的顶层脚本

当前项目根目录可直接运行的脚本包括：

- [smoke_test.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/smoke_test.py)
- [install_apk.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/install_apk.py)
- [launch_app.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/launch_app.py)
- [detect_current_page.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/detect_current_page.py)
- [inspect_runtime_bridge.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/inspect_runtime_bridge.py)
- [enter_game.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/enter_game.py)
- [open_daily_required.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/open_daily_required.py)
- [run_daily_required_phase1.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/run_daily_required_phase1.py)
- `python -m android_game_bot.tasks.daily`（日常任务入口，当前用于三境副本轮询）

说明：

- 所有代码使用方法、运行命令、环境变量和产物目录统一维护在本文第 8 节。
- `AGENTS.md` 现在只保留 Codex 工作约束与联调注意事项，不再重复脚本使用说明。

---

## 3. 已完成的模块能力

### 3.1 设备与运行基础

核心文件：

- [device.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/android_game_bot/device.py)
- [config.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/android_game_bot/config.py)
- [logging_utils.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/android_game_bot/logging_utils.py)
- [exceptions.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/android_game_bot/exceptions.py)

已具备能力：

- 连接 `emulator-5554`
- 检查设备在线状态
- 获取设备信息
- 保存截图
- 点击、滑动、返回
- 启动应用、停止应用
- 安装 APK
- 导出 UI hierarchy

### 3.2 APK 与应用启动

核心文件：

- [apk_utils.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/android_game_bot/apk_utils.py)
- [install_apk.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/install_apk.py)
- [launch_app.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/launch_app.py)

已具备能力：

- 自动解析 APK 包名和启动 Activity
- 兼容中文 APK 文件名
- 安装 `斗罗大陆.apk`
- 启动游戏 APK 并留档

### 3.3 页面识别

核心文件：

- [page_detector.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/android_game_bot/page_detector.py)

当前已支持识别的页面类型：

- `game_main_entry`
- `hunt_beast_forest`
- `daily_required`
- `equipment_overlay`
- `speed_settings_dialog`
- `launch_notice_dialog`
- `launch_home`
- `server_selection`

说明：

- 游戏主流程不是标准原生控件页面，主体是 `Laya/Canvas` 渲染
- 因此页面识别主策略是“截图锚点 + 少量 UI shell 特征”
- 不能依赖 DOM / 常规控件树做完整业务驱动

### 3.4 动作层

核心文件：

- [actions.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/android_game_bot/actions.py)

当前已接入的主要动作：

- `tap_hunt_beast_entry(...)`
- `tap_daily_required_entry(...)`
- `ensure_daily_required_page(...)`
- `scan_daily_required_visible_tasks(...)`
- `scan_daily_required_all_tasks(...)`
- `run_daily_required_phase1(...)`
- `challenge_forest_region(..., region_key=...)`
- `challenge_year_3300_beast(...)`
- `watch_realm_refresh_and_fight(...)`
- `enter_game_main_page(...)`
- 三境轮询：`watch_realm_refresh_and_fight(..., region_keys=("sea_god_realm","luosha_realm","angel_realm"))`

---

## 4. 已实机验证通过的链路

以下内容不是“只写了代码”，而是已经在模拟器上跑通过。

### 4.1 基础环境链路

- `python smoke_test.py` 可连接设备并截图
- APK 可安装到模拟器
- 游戏可正常启动

### 4.2 启动到主界面链路

脚本：

- [enter_game.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/enter_game.py)

已验证链路：

1. 启动游戏
2. 经过白屏/账号加载过渡
3. 自动关闭启动通知弹窗
4. 从启动首页进入“加载游戏主程序”
5. 等待进入游戏主界面

最新成功产物：

- 日志：[enter_game_20260401_144522.log](/mnt/d/ai_code/ai_vibecode/android-game-bot/artifacts/logs/enter_game_20260401_144522.log)
- 主界面截图：[enter_game_20260401_144633.png](/mnt/d/ai_code/ai_vibecode/android-game-bot/artifacts/screenshots/enter_game_20260401_144633.png)
- 日志：[enter_game_20260329_183841.log](/mnt/d/ai_code/ai_vibecode/android-game-bot/artifacts/logs/enter_game_20260329_183841.log)
- 主界面截图：[enter_game_20260329_183958.png](/mnt/d/ai_code/ai_vibecode/android-game-bot/artifacts/screenshots/enter_game_20260329_183958.png)

### 4.3 魂兽森林年份挑战链路

已验证：

- `3300年魂兽` 可自动进入可打项
- 可点击挑战
- 可等待战斗结束
- 可截取奖励区域
- 可点击确认

说明：

- 这是当前最完整、最稳定的一条战斗闭环
- 相关实现已固化在 [actions.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/android_game_bot/actions.py)

### 4.4 天使之境挑战进入链路

已验证：

- 已确认天使之境正确挑战按钮不是顶部黄色图标区域
- 已确认正确挑战点位可进入战斗

说明：

- “进入战斗”这一段已经确认成立
- 但天使/罗刹完整自动轮询闭环还需要再做一轮统一回归

### 4.5 三境副本轮询（海神 > 罗刹 > 天使）

脚本入口：

- `python -m android_game_bot.tasks.daily`

当前已验证：

- 可从当前游戏界面恢复到魂兽森林（通过“猎捕魂兽”入口）
- 可按优先级依次进入 `海神之境 -> 罗刹之境 -> 天使之境` 详情页
- 可在详情页识别“挑战”按钮是否可用；冷却中会切换到下一个之境继续轮询（不会去点 `xxxx年魂兽`）

2026-04-01 补充修复（防误点年份副本）：

- 修复偶发误点到 `3400/3500年魂兽`（未解锁）导致“把年份页当成三境冷却页”的问题
- 通过“锚点颜色签名 + 锚点位置约束”过滤模板假匹配，避免把详情页误判为总览
- 在进入详情页后增加“彩色条带”校验：若打开的是灰色年份页，立即 `back` 回退并重试
- 三境点击点位上移（轻微偏上），降低点到下方年份行的概率

2026-04-01 补充修复（“卡在天使之境/退出确认/账号页 WebView”恢复）：

- 修复“停留在天使/海神/罗刹详情页时，锚点模板不可见（列表滚到最顶）导致误判为 unknown，继而乱点左侧栏”的问题
- 新增恢复策略：检测到详情页彩色条带（黄/紫/蓝）且锚点缺失时，点击顶部条带中心收起详情面板，再回到稳定总览继续轮询
- 补齐退出确认弹窗处理：当出现 `Are you sure to exit the current game?` 时，自动点击 `Continue`（绝不点 `Exit`）
- 补齐“账户首页”WebView 覆盖层处理：检测到 `android.webkit.WebView` 标题为“账户首页”时自动 `back` 退出，避免覆盖森林界面导致锚点/颜色识别失效

2026-04-01 实机回归补充（优先级与开打顺序确认）：

- 已确认在三境混合状态下能按优先级 `海神 -> 罗刹 -> 天使` 依次探测并在可挑战时开打（只打三境，不会去点 `xxxx年魂兽`）
- 日志：[daily_realm_watch_20260401_200650.log](/mnt/d/ai_code/ai_vibecode/android-game-bot/artifacts/logs/daily_realm_watch_20260401_200650.log)

2026-04-01 补充修复（顶优先级“临界刷新”防错过）：

- 现象：海神之境在冷却计时临近结束时（例如倒计时 `00:00:06`），`挑战` 按钮仍为灰色，脚本会判定为冷却并切到罗刹/天使；若此时罗刹/天使可打，脚本可能先进入低优先级战斗，导致用户体感“海神明明马上好了却没打”。
- 证据：截图显示当时海神仍处于冷却且挑战按钮灰色：[sea_god_realm_detail_probe_wait7_20260401_203528.png](/mnt/d/ai_code/ai_vibecode/android-game-bot/artifacts/screenshots/sea_god_realm_detail_probe_wait7_20260401_203528.png)；对应日志里明确记录“海神之境 still cooling down”： [daily_realm_watch_20260401_203324.log](/mnt/d/ai_code/ai_vibecode/android-game-bot/artifacts/logs/daily_realm_watch_20260401_203324.log)
- 修复：新增“顶优先级宽限复测 + 开打前复查顶优先级”两层策略（默认开启），尽量保证优先级严格为 `海神 > 罗刹 > 天使`。
- 新增可调参数（环境变量）：
  - `REALM_WATCH_TOP_GRACE_SECONDS`（默认 10）：顶优先级冷却时，最多再等 N 秒复测挑战按钮是否变黄。
  - `REALM_WATCH_TOP_GRACE_POLL_SECONDS`（默认 2）：复测间隔。
  - `REALM_WATCH_RECHECK_TOP_PRIORITY_BEFORE_LOWER_FIGHT`（默认 1）：低优先级可打时，是否先复查顶优先级。

2026-04-01 运行效率优化（轮询更灵敏）：

- 默认轮询间隔从 10s 下调到 5s（不设置 `REALM_WATCH_POLL_SECONDS` 时也更快响应刷新；如只想低频检查可把 `REALM_WATCH_POLL_SECONDS` 调大，例如 30~3600，但刷新后开打会相应延迟）。
- 修复“打开三境详情页后不必要的 7 秒过渡等待”：详情页经常被 `PageDetector` 判为 `unknown`，旧逻辑会误以为还在加载而强制等满多轮；现在改为只要检测到三境彩色条带（海神/罗刹/天使）就立即继续，不再额外等待。
- `tap_hunt_beast_entry(...)` 的调试抓图默认不再 dump UI hierarchy（Canvas 游戏 UI dump 高延迟且不稳定），避免“回主界面后再次进入猎捕魂兽”阶段卡顿。

2026-04-02 抢刷新窗口优化（减少“开打前复查”耗时）：

- 现象：在低优先级（罗刹/天使）已可挑战时，脚本为了确保优先级，会在开打前复查顶优先级（海神）。在 Overlay 状态不稳定或截图耗时较高时，复查可能触发多轮 `ensure_hunt_beast_forest_overview` 恢复，产生分钟级延迟，导致“副本刷新后 1 分钟内就被别人打走”的窗口被错过。复现日志见：[问题.txt](/mnt/d/ai_code/ai_vibecode/android-game-bot/问题.txt)。
- 修复（不依赖 OCR，仍基于截图锚点/颜色组件识别）：
  - 截图加速：在模拟器（`emulator-*`）上，`device.screenshot(...)` 默认优先使用 `adb exec-out screencap -p`（更快），避免 `uiautomator2` 截图导致的 10s+ 延迟。可通过 `SCREENSHOT_BACKEND=adb/uiautomator2/auto` 覆盖策略。
  - 复查去重：新增 `REALM_WATCH_RECHECK_TOP_MIN_INTERVAL_SECONDS`，顶优先级在本轮刚探测过时，低优先级可打将直接跳过复查并立即开打，降低“为抢窗口付出复查成本”的概率。
  - 冷却记录与跳过复查：在副本成功挑战后，记录该副本的“预计下次刷新时间”（基于 `REALM_WATCH_COOLDOWN_SECONDS`，默认 3600s）。当预计顶优先级距离刷新仍很久（>`REALM_WATCH_RECHECK_TOP_SKIP_IF_REMAINING_SECONDS_GT`，默认 60s）时，低优先级可打将跳过顶优先级复查，直接开打，减少无意义复查。
    - 记录会持久化到 `artifacts/realm_watch_state.json`，脚本重启后仍可继续使用估算；如需清空估算，直接删除该文件即可。
  - 冷却切换加速：在某个之境判定为冷却后，切换到下一个之境前，优先通过“再次点击同名之境条/列表行”返回魂兽森林总览（更快、更稳定），失败才回退到 `ensure_hunt_beast_forest_overview(...)` 的重恢复。
  - 调试超时更准确：`watch_realm_refresh_and_fight(...)` 在循环内部补充了超时检查，`REALM_WATCH_TIMEOUT_SECONDS` 用于 smoke/回归时不再出现“设置 120 秒却跑了好几分钟才退出”的现象（仍可能被单次恢复/返回动作延迟几十秒，但不会分钟级拖延）。
  - 日志可读性：三境相关日志统一携带 key，例如 `sea_god_realm(海神之境)`，即使终端编码不一致也能通过 key 判断当前处于哪个之境。

2026-04-02 启动链路弹窗增强（充值回馈等）：

- 现象：进入主界面后可能弹出“充值回馈”等 Canvas 弹窗，`PageDetector` 可能判为 `unknown`，导致 `enter_game.py` 卡住超时。
- 修复：在 `enter_game_main_page(...)` 中，当检测到“亮中心面板 + 暗边框”的模态弹窗特征时，自动尝试点击右上角关闭（X）候选点位并以“内容变化”做校验，然后继续推进到主界面。

2026-04-01 稳定性修复（三境挑战误判与误点）：

- 修复“挑战按钮误判为可打”：之前三境详情页的挑战按钮搜索区域过大，会把上方道具/技能图标的黄色像素误判成“挑战按钮可用”，导致脚本错误进入挑战流程。
- 修复“冷却中仍强制点击挑战坐标”：之前为了稳定点位引入了 `challenge_tap_ratio`，但在按钮未被判定为黄色可用时也会强制点击，导致进入“等待胜利页”但实际没开战。
- 变更：
  - 三境的 `challenge_button_search_box` 收窄到真实挑战按钮区域，降低假阳性。
  - `challenge_tap_ratio` 仅在“已检测到黄色挑战按钮可用”时才用于点击。

2026-04-01 稳定性修复（魂兽森林 Overlay 复位，禁止漂移到年份魂兽）：

- 新增“Overlay 复位”动作：当脚本处于魂兽森林 Overlay 且锚点缺失时，不再优先使用 `back`（会弹出退出确认），改为：
- 先尝试点击右上角关闭（X）或详情头部区域，收起详情面板回到稳定总览；仍不稳定则点击左下角“返回”按钮回退；最后才兜底使用 `back` 并由 `PopupHandler` 点 `Continue`（绝不退出）。
- 目的：避免误进入 `3400/3500年魂兽` 列表并卡住，确保只打三境（海神/罗刹/天使）。

2026-04-01 实机回归补充（三境副本：海神之境一次挑战闭环）：

- 触发条件：海神之境刷新为可挑战（挑战按钮变黄）
- 结果：脚本成功完成“进入魂兽森林 -> 进入海神之境 -> 点击挑战 -> 进入战斗 -> 识别胜利页 -> 截奖励图 -> 点击确认”
- 日志：[daily_realm_watch_20260401_234257.log](/mnt/d/ai_code/ai_vibecode/android-game-bot/artifacts/logs/daily_realm_watch_20260401_234257.log)
- 奖励截图（裁切）：[challenge_sea_god_realm_reward_crop_20260401_234731.png](/mnt/d/ai_code/ai_vibecode/android-game-bot/artifacts/screenshots/challenge_sea_god_realm_reward_crop_20260401_234731.png)

2026-04-01 实机回归补充：

- 使用 `REALM_WATCH_TIMEOUT_SECONDS=180` 跑通“进入魂兽森林 -> 依次探测三境详情页 -> 冷却判定 -> 轮询重试 -> 超时退出”的完整轮询链路
- 本次回归期间三境均处于冷却，脚本按预期超时退出并输出清晰 `last_error`
- 日志：[daily_realm_watch_20260401_144742.log](/mnt/d/ai_code/ai_vibecode/android-game-bot/artifacts/logs/daily_realm_watch_20260401_144742.log)
- 轮询截图：[daily_run_20260401_145052.png](/mnt/d/ai_code/ai_vibecode/android-game-bot/artifacts/screenshots/daily_run_20260401_145052.png)

仍需回归验证：

- 长周期挂机（例如 `REALM_WATCH_POLL_SECONDS=3600`）下的稳定性：随机活动弹窗/WebView 覆盖层是否都能自动清理并持续轮询
- 天使之境在不同胜利页样式下的“奖励截图 + 点击确认”稳定性（当前已验证进入战斗链路与挑战按钮识别，但仍需更多样本覆盖）

---

## 5. 当前代码状态判断

### 5.1 已经比较稳的部分

- 设备连接与日志体系
- APK 安装与应用启动
- 当前页面抓图和识别
- 进入主界面脚本
- `3300年魂兽` 战斗闭环

### 5.2 已实现但仍需回归验证的部分

- [tasks/daily.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/android_game_bot/tasks/daily.py) 中的自动轮询流程
- `watch_realm_refresh_and_fight(...)`
- 海神之境 / 罗刹之境 / 天使之境自动刷新观察与自动开打的整合闭环

说明：

- 这部分代码已经接进去了
- 现在已在 `tasks/daily.py` 中接入 `enter_game_main_page(...)`：当设置 `APP_PACKAGE/APP_ACTIVITY` 并由脚本启动应用时，会先自动进入主界面，再进入魂兽森林并开始三境轮询
- 若不希望脚本重启游戏（例如你已手动登录并停在主界面），可以不设置 `APP_PACKAGE/APP_ACTIVITY`，此时会跳过启动与进主界面阶段，直接从当前画面恢复并进入轮询

---

## 6. 当前已知约束与风险

### 6.1 游戏不是标准控件应用

- 主界面和主要玩法页是 Canvas 渲染
- 不能指望通过 DOM 或常规控件树直接完成业务自动化
- 主方案仍然是截图锚点 / 状态判断 / 坐标点击

### 6.2 坐标与分辨率绑定

- 当前大量已验证坐标，默认基于 `1080x2400`
- 当前验证设备是 `Medium Phone API 36.1`
- 如果模拟器分辨率、缩放或布局变化，需要重新回归

### 6.3 启动链路存在多阶段过渡页

启动阶段实际会经过：

- 白屏加载
- 账号欢迎/切换过渡
- 启动通知弹窗
- 启动首页
- “加载游戏主程序”进度页

因此启动脚本不能用短超时，也不能把所有 `unknown` 都当失败。

---

## 7. 建议的下一步

建议按这个顺序继续：

1. 长周期挂机回归：保持 `REALM_WATCH_TIMEOUT_SECONDS` 为空，跑满 1~2 小时，观察是否会被随机活动弹窗/WebView 覆盖层打断
2. 三境都可打时的优先级回归：验证严格顺序 `海神 > 罗刹 > 天使`，以及“低优先级可打时不因复查造成窗口错失”
3. 胜利页样式回归：覆盖不同胜利页皮肤下的“奖励截图 + 点击确认”稳定性
4. 再继续扩展弹窗处理、页面识别和日常任务流

---

## 8. 代码使用说明

本节统一说明项目如何运行。推荐直接在 Windows PowerShell 中执行与设备相关的脚本；如在 WSL/Codex 环境中遇到 `WSL ERROR: UtilBindVsockAnyPort:307: socket failed 1`，请改用 Windows PowerShell 或 Codex 非沙箱环境执行。

### 8.1 推荐运行前置

```powershell
cd D:\ai_code\ai_vibecode\android-game-bot
$env:ADB_PATH="C:\Users\admin\AppData\Local\Android\Sdk\platform-tools\adb.exe"
$env:AAPT_PATH="C:\Users\admin\AppData\Local\Android\Sdk\build-tools\36.1.0\aapt.exe"
$env:ANDROID_SERIAL="emulator-5554"
```

当前确认可用的关键路径：

- AVD：`C:\Users\admin\.android\avd\Medium_Phone_API_36.1.ini`
- AVD 目录：`C:\Users\admin\.android\avd\Medium_Phone.avd`
- `adb.exe`：`C:\Users\admin\AppData\Local\Android\Sdk\platform-tools\adb.exe`
- `aapt.exe`：`C:\Users\admin\AppData\Local\Android\Sdk\build-tools\36.1.0\aapt.exe`
- APK 包名：`com.qcfx.dldljshjb`
- 启动 Activity：`com.qyhj.qcfx.micro.MainActivity`

### 8.2 根目录脚本说明

- [smoke_test.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/smoke_test.py)：连接设备、打印设备信息、保存截图
- [install_apk.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/install_apk.py)：安装 APK，并输出解析出的包名与启动信息
- [launch_app.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/launch_app.py)：启动已安装应用，处理通用弹窗并截图
- [enter_game.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/enter_game.py)：启动并自动进入游戏主界面
- [open_daily_required.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/open_daily_required.py)：从当前游戏界面进入“每日必做”页面并校验结果
- [run_daily_required_phase1.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/run_daily_required_phase1.py)：整页扫描“每日必做”列表，并只执行已完成项目的“领取”；`前往` 任务先识别并输出为待处理清单，后续再按任务细分实现
- [detect_current_page.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/detect_current_page.py)：抓当前截图和 UI dump，输出页面识别结果
- [inspect_runtime_bridge.py](/mnt/d/ai_code/ai_vibecode/android-game-bot/inspect_runtime_bridge.py)：读取运行时桥接日志
- `python -m android_game_bot.tasks.daily`：轮询三境副本并在刷新后自动开打
- `android_game_bot.actions.run_daily_required_arena_task(...)`：从当前状态恢复到“每日必做 -> 斗魂场”，执行斗魂场匹配流程

### 8.3 常用运行命令

冒烟测试：

```powershell
cd D:\ai_code\ai_vibecode\android-game-bot
$env:ANDROID_SERIAL="emulator-5554"
.\.conda\python.exe smoke_test.py
```

安装 APK：

```powershell
cd D:\ai_code\ai_vibecode\android-game-bot
.\.conda\python.exe install_apk.py
```

启动应用并处理启动弹窗：

```powershell
cd D:\ai_code\ai_vibecode\android-game-bot
.\.conda\python.exe launch_app.py
```

启动并进入游戏主界面：

```powershell
cd D:\ai_code\ai_vibecode\android-game-bot
# 可选：覆盖默认包名与 Activity
# $env:APP_PACKAGE="com.qcfx.dldljshjb"
# $env:APP_ACTIVITY="com.qyhj.qcfx.micro.MainActivity"
.\.conda\python.exe enter_game.py
```

打开“每日必做”：

```powershell
cd D:\ai_code\ai_vibecode\android-game-bot
.\.conda\python.exe open_daily_required.py
```

执行“每日必做”首阶段流程：

```powershell
cd D:\ai_code\ai_vibecode\android-game-bot
.\.conda\python.exe run_daily_required_phase1.py
```

调试执行斗魂场任务 1 次：

```powershell
cd D:\ai_code\ai_vibecode\android-game-bot
.\.conda\python.exe -c "from android_game_bot.config import load_runtime_config; from android_game_bot.device import AndroidDeviceClient; from android_game_bot.page_detector import PageDetector; from android_game_bot.logging_utils import setup_logging; from android_game_bot.config import get_project_paths; from android_game_bot.actions import run_daily_required_arena_task; paths=get_project_paths(); paths.ensure(); logger, _ = setup_logging(paths, logger_name='run_daily_required_arena_task_manual'); cfg=load_runtime_config(); device=AndroidDeviceClient(serial=cfg.device_serial, adb_path=cfg.adb_path, logger=logger).connect(require_uiautomator2=False); detector=PageDetector(logger); print(run_daily_required_arena_task(device, max_runs=1, page_detector=detector, logger=logger))"
```

已知现状：

- “从当前状态恢复到每日必做，再进入斗魂场主页”已经实机验证通过。
- `匹配对手` 按钮仍存在点位偏差，当前候选点会跳到斗魂场奖励页；这一块还需要继续做图像定位或进一步校准坐标。

识别当前页面：

```powershell
cd D:\ai_code\ai_vibecode\android-game-bot
.\.conda\python.exe detect_current_page.py
```

读取运行时桥接信息：

```powershell
cd D:\ai_code\ai_vibecode\android-game-bot
.\.conda\python.exe inspect_runtime_bridge.py
```

### 8.4 三境副本挂机方式

当前三境优先级固定为：`海神之境 > 罗刹之境 > 天使之境`。即使手动只选其中 1-3 个副本，实际执行顺序也始终按这个优先级排序。

调试跑法：

```powershell
cd D:\ai_code\ai_vibecode\android-game-bot
$env:REALM_WATCH_REGIONS="海神,罗刹,天使"
$env:REALM_WATCH_POLL_SECONDS="5"
$env:REALM_WATCH_TIMEOUT_SECONDS="600"
.\.conda\python.exe -m android_game_bot.tasks.daily
```

挂机跑法：

```powershell
cd D:\ai_code\ai_vibecode\android-game-bot
$env:REALM_WATCH_REGIONS="海神,罗刹"
$env:REALM_WATCH_POLL_SECONDS="30"
$env:REALM_WATCH_PREWAKE_SECONDS="120"
$env:REALM_WATCH_TIMEOUT_SECONDS=""
# 可选：模拟器上建议 adb 截图
# $env:SCREENSHOT_BACKEND="adb"
.\.conda\python.exe -m android_game_bot.tasks.daily
```

说明：

- `REALM_WATCH_REGIONS` 支持 `sea_god_realm,luosha_realm,angel_realm` 或 `海神,罗刹,天使`
- `REALM_WATCH_PREWAKE_SECONDS` 默认 120，即按最早预计刷新时间提前 2 分钟恢复短轮询
- `Ctrl+C` 可停止脚本

### 8.5 关键环境变量

通用：

- `ANDROID_SERIAL`：目标设备序列号，默认 `emulator-5554`
- `ADB_PATH`：`adb.exe` 路径
- `AAPT_PATH`：`aapt.exe` 路径
- `APK_PATH`：APK 文件路径
- `APP_PACKAGE`：应用包名
- `APP_ACTIVITY`：启动 Activity

三境轮询相关：

- `REALM_WATCH_REGIONS`：手动选择要监控的副本，支持 1-3 个，支持中文或英文别名
- `REALM_WATCH_POLL_SECONDS`：短轮询间隔，默认 5
- `REALM_WATCH_PREWAKE_SECONDS`：预计刷新前的预唤醒时间，默认 120
- `REALM_WATCH_TIMEOUT_SECONDS`：整体超时，不设置则持续运行
- `REALM_WATCH_TOP_GRACE_SECONDS`：顶优先级冷却末尾的宽限复测时间，默认 10
- `REALM_WATCH_TOP_GRACE_POLL_SECONDS`：宽限复测间隔，默认 2
- `REALM_WATCH_RECHECK_TOP_PRIORITY_BEFORE_LOWER_FIGHT`：低优先级开打前是否复查顶优先级，默认开启
- `REALM_WATCH_RECHECK_TOP_MIN_INTERVAL_SECONDS`：顶优先级刚探测过时的最小复查间隔
- `REALM_WATCH_RECHECK_TOP_SKIP_IF_REMAINING_SECONDS_GT`：顶优先级预计刷新还很久时跳过复查的阈值
- `REALM_WATCH_COOLDOWN_SECONDS`：副本成功挑战后的假定冷却时长，默认 3600
- `SCREENSHOT_BACKEND`：截图后端，`auto`/`adb`/`uiautomator2`

### 8.6 运行产物目录

- `artifacts/logs`：运行日志
- `artifacts/screenshots`：正常运行截图与奖励裁切图
- `artifacts/failures`：失败现场截图与调试截图
- `artifacts/realm_watch_state.json`：三境冷却估算状态文件，删除即可清空估算

---

## 9. 当前结论

截至目前，这个项目已经不再是“只有脚手架”的状态，而是已经具备以下实用基础：

- 能从启动阶段自动进入游戏主界面
- 能识别多个关键页面
- 能执行部分魂兽森林挑战链路
- 能记录日志、截图和失败现场

下一阶段的重点，不再是补基础设施，而是把“进入主界面后的游戏内任务流”继续做稳。
