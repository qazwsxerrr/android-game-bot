# 项目简介

本项目是一个基于 `Windows + Android Emulator + adb + Python + uiautomator2` 的安卓游戏自动化工程。

当前重点：

- 稳定设备连接、截图、日志与异常留档
- 稳定“启动游戏 -> 进入主界面 -> 进入游戏内功能页”的基础链路
- 用“截图锚点/模板 + UI shell + 少量运行时日志”推进游戏自动化

代码使用方法、运行命令、环境变量、产物目录统一维护在
[DEVELOPMENT_PROGRESS.md](/mnt/d/ai_code/ai_vibecode/android-game-bot/DEVELOPMENT_PROGRESS.md)。

## Codex 要求

- 优先修改现有文件，非必要不要新增文件或大改目录结构。
- `device.py` 是设备能力唯一入口；动作层和任务层不要直接散落调用 `adb`。
- `tasks/daily.py` 只负责编排，不直接耦合底层设备细节。
- 系统弹窗优先使用 `uiautomator2`；游戏业务流不要假设能靠控件树直接驱动。
- 游戏主流程以截图锚点、模板匹配、颜色特征为主，不要把 OCR 当作唯一依赖。
- 坐标点击必须带状态校验与失败留档，默认最多重试 3 次。
- 失败时保留 `before/after` 截图、日志和必要的调试信息。
- 优先保留现有公共函数名，避免无必要改动外部调用面。
- 没有用户明确要求时，不要擅自扩展完整游戏逻辑。

## 联调注意事项

- 与设备/adb 交互时，优先在 Windows PowerShell 或 Codex 非沙箱环境执行。
- 当前项目允许 Codex 在非沙箱环境中调用 Windows PowerShell、项目 Windows Python（`.\.conda\python.exe`）和 `adb.exe` 做实机验证、截图采集、日志抓取与自动化回归。
- 在 WSL 中直接拉起 Windows `python.exe` / `adb.exe` 可能触发 `WSL ERROR: UtilBindVsockAnyPort:307: socket failed 1`。
- 如必须在 WSL 中运行，优先使用 WSL 原生 Python + Linux 版 `adb`。
- 当从 WSL/Codex 调用 Windows Python 时，不要把 `/mnt/d/.../script.py` 这类 WSL 路径直接作为脚本参数传给 `python.exe`；Windows Python 可能把它错误解释成 `D:\mnt\d\...` 并报 `can't open file`。
- 这类场景优先使用两种方式：
  - 在项目目录下直接调用 `python.exe -c "import xxx; raise SystemExit(xxx.main())"`
  - 或显式传入 Windows 路径形式的脚本路径
- 除非已经确认路径语义正确，否则不要再用“Windows Python + WSL `/mnt/...` 脚本路径”这种组合。

## 已知技术前提

- 游戏主界面主要是 `Laya/Canvas` 渲染，不能依赖 DOM/原生控件树直接完成业务驱动。
- 当前重点副本链路是三境轮询：海神之境 > 罗刹之境 > 天使之境。
- 当前文档分工：
  - [AGENTS.md](/mnt/d/ai_code/ai_vibecode/android-game-bot/AGENTS.md)：只描述 Codex 工作约束与注意事项
  - [DEVELOPMENT_PROGRESS.md](/mnt/d/ai_code/ai_vibecode/android-game-bot/DEVELOPMENT_PROGRESS.md)：记录开发进度、运行方式与代码使用说明
