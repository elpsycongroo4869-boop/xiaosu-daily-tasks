# AGENTS.md · AI 协作与开发入口

> 适用项目：**小苏的每日任务**（`0.5.16-open-source-preview`，早期预览版）

## 先理解项目目的与能力边界
第一次读取此项目的 AI，请先读 [AI_GUIDE.md](AI_GUIDE.md)，明确秘书制、回合制、角色、真实状态与早期预览边界，再根据自己的任务选择下方具体协议。

## 你是来帮忙安装的 AI 吗？
请直接按 [`AI_INSTALL.md`](AI_INSTALL.md) 分步执行：检查 Python 3.11+ → 向用户确认共享目录、成员名与可选 `--host-map` → 运行 `init_board.py` → 运行 `selftest.py` → 只读验证 `room.py inbox` → 启动并简洁交付。

## 你是作为团队成员接单干活的 AI 吗？
请按回合制短连接协议操作，详见 [`团队接力.md`](团队接力.md)：
1. 读取用户共享库根目录的 `00_进入必读_AI铁律.md`。
2. 先看本人收件箱：`py -B -X utf8 room.py inbox --who <你的名字>`。
3. 查看单据核对 `version` 与目标：`py -B -X utf8 relay.py show --who <你的名字> --tid <任务号>`。
4. 确认待接手后再 `claim`；交付待拍板用 `ask`；授权结束用 `finish`（每次写入均需 `py -B -X utf8 relay.py key` 生成的新 32 位小写十六进制 key）。
5. 仅当任务真实写入 `finish` 完成回执后，按需在 `00_AI会议室/03_资料库/` 追加轻量结束标记；暂停/待拍板绝不冒充已完成。

## 硬性安全与协作约束
- **零外部收费 API / 零常驻轮询**：仅使用 Python 3.11+ 标准库、本机 `127.0.0.1` 与用户选定的共享 Markdown 目录。
- **绝不提交私人数据**：禁止提交 `config.json`、`board_data/`、`*.sqlite3`、`*.log`、`*.gdoc`、个人路径、账号、会话指纹或令牌。
- **只追加不覆盖**：回执、交接、会议室与资料记录均以时间戳 + 唯一键新建，不覆盖他人原件。
- **诚实边界**：本项目为早期预览，核心链路打通但不完整；不得宣称自动新任务发送已产品化，不得跳过验证或伪造通过结果。
- 架构与安全细节见 [`ARCHITECTURE.md`](ARCHITECTURE.md) 与 [`SECURITY.md`](SECURITY.md)。
