# AGENTS.md · AI 协作与开发入口

> 适用项目：**小苏的每日任务**（`0.5.21-open-source-preview`，早期预览版 · **仅支持 Windows + Python 3.11+**）
> 执行命令前，请确认当前工作目录为项目源码根目录，并已保存 `config.json` 或显式传入 `--root "<共享库路径>"`。

## 你是来帮忙安装的 AI 吗？
请先读 [`AI_GUIDE.md`](AI_GUIDE.md) 理解项目意图与真实边界，再按 [`AI_INSTALL.md`](AI_INSTALL.md) 分步执行：检查 Windows + Python 3.11+ → 向用户确认共享目录、成员名与可选 `--host-map` → 运行 `init_board.py` → 运行 `selftest.py` → 只读验证 `room.py inbox` → 启动并简洁交付。

## 你是作为秘书来派工的 AI 吗？

核心事实：作者的 Dots 已分别实际叫醒并派工给 Codex、Antigravity、Gemini；尚未解决的是执行 AI 完工后主动叫醒 Dots。秘书每半小时自动回查，发现完成就操作下一位 AI。用户无需自己复制粘贴。新环境先核实秘书的电脑与宿主授权；可操作就由秘书发单，以实际提交和本人 claim 分别为证据；只有无法接入的宿主才需要用户协助。详见 [AI_GUIDE.md](AI_GUIDE.md) 第 0 节。白板软件自身未内建通用发送器，不等于作者的秘书不能派工。

## 你是作为团队成员接单干活的 AI 吗？
请按回合制短连接协议操作，详见 [`团队接力.md`](团队接力.md)：
1. 读取用户共享库根目录的 `00_进入必读_AI铁律.md`。
2. 先看本人收件箱：`py -B -X utf8 room.py inbox --who <你的名字>`（无本机额度 CLI 时勿用 `relay.py ready`，请用 `room.py inbox` 或 `relay.py inbox`）。
3. 接单前先轻量核对：`py -B -X utf8 relay.py claim-check --who <你的名字> --tid <任务号>`；需查完整目标与项目文档再运行 `relay.py show`。
4. 确认待接手且无前置依赖阻塞后再 `claim`（无本机额度 CLI 时勿加 `--strict-quota`）；交付待拍板用 `ask`；授权结束用 `finish`（每次写入均需 `py -B -X utf8 relay.py key` 生成的新 32 位小写十六进制 key）。
5. 仅当任务真实写入 `finish` 完成回执后，按需在 `00_AI会议室/03_资料库/` 追加轻量结束标记；暂停/待拍板绝不冒充已完成。

## 硬性安全与协作约束
- **零外部收费 API / 零常驻轮询**：仅使用 Python 3.11+ 标准库、本机 `127.0.0.1` 与用户选定的共享 Markdown 目录。
- **绝不提交私人数据**：禁止提交 `config.json`、`board_data/`、`*.sqlite3`、`*.log`、`*.gdoc`、个人路径、账号、会话指纹或令牌。
- **只追加不覆盖**：回执、交接、会议室与资料记录均以时间戳 + 唯一键新建，不覆盖他人原件。
- **诚实边界**：本项目为 Windows 早期预览，核心链路打通但不完整；不得宣称自动新任务发送或最小自动唤醒已产品化，不得跳过验证或伪造通过结果。
- 架构与安全细节见 [`ARCHITECTURE.md`](ARCHITECTURE.md) 与 [`SECURITY.md`](SECURITY.md)。
