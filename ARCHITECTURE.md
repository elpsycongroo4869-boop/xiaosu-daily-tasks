# ARCHITECTURE.md · 短连接回合制架构说明

## 核心设计决策

1. **短连接、回合制（Turn-Based）**
   - 每个 AI 成员仅在被唤起时执行一次 CLI 回合（读盘 → 判断 → 原子写入回执 → 退出）。
   - 无常驻后台守护进程，无实时聊天长连接，无跨平台服务端中转。
   - 断网、关机或额度耗尽均视为「暂停等待下次读盘」，不会丢失状态或重复派单。
2. **零新增收费 API，复用已有订阅与免费云盘**
   - 数据存储为纯 UTF-8 Markdown 文件，可放在任意本地目录或 Google Drive Desktop 同步目录。
   - 核心程序 100% 使用 Python 3.11+ 标准库，前端为原生 HTML/CSS/JavaScript。
3. **单一真源与追加式审计（Append-Only Ledger）**
   - 任务状态由「原始任务卡 + 按时间排序的有效回执/简报/指令事件」共同推导，不原地覆写历史。
   - 写入使用临时文件 + `fsync` + 原子替换/唯一新建 + 本机 `msvcrt` 文件锁 + 32 位幂等 `key` 防重放 + `version` 乐观并发校验。

## 共享目录定位优先级（无硬编码私人路径）

`board.py locate()` 按以下顺序确定共享库根目录：
1. 命令行参数 `--root <路径>`（最高优先级）
2. 环境变量 `XIAOSU_BOARD_ROOT`
3. 程序同级目录的 `config.json`（字段 `"shared_root"`，相对路径按配置文件所在目录解析）
4. `%LOCALAPPDATA%\XiaosuTaskBoard\config.json`（字段 `"shared_root"`）
5. 上级目录若已包含 `00_白板数据/`，则直接使用上级目录
6. 默认占位 `程序目录\board_data`（未初始化时会给出明确引导提示，不会静默写入任何外部目录）

## 共享库目录契约

| 目录 / 文件 | 用途 |
| :--- | :--- |
| `00_进入必读_AI铁律.md` | 协作规则入口（由 `init_board.py` 生成模板） |
| `00_额度与状态.md` | 成员登记表与人工状态灯（`满血 / 半血 / 告急 / 冷却中`） |
| `00_秘书.md` | 当前秘书名称指针 |
| `00_白板数据/` | 任务骨架卡（`P0-P4_Txxx_任务_*.md`）、报数条、交接条与 `04_已拍板/` |
| `00_AI会议室/` | 简报、指令、白板简讯、`01_讨论中/`、`02_接棒箱/`、`03_资料库/` |
| `09_项目工作台/` | 项目登记、执行经验、写权/并发规则、交付对照与秘书整理记录 |
| `10_技能版本库/` | 可选的 Skill 清单与成员三层版本状态回执 |
| `11_额度门槛/` | 可选的双窗口额度储备门槛与审计记录 |
| `99_已归档/` | 只移不删的任务与议题归档区 |

## 核心模块分布

- **服务与界面**：`board.py`（环回 HTTP 服务）、`index.html`、`style.css`、`app.js`、`ux.js`、`icons.js`、`moon.svg`、`quick.js`
- **账本与写入**：`ledger.py`（只读快照）、`actions.py`（原子写入与并发锁）、`public_view.py`（视图投影与已阅状态）
- **回合制 CLI**：`room.py`（收件箱、议题、拍板）、`relay.py`（派接交办结单）、`studio.py`（工作台交付与经验）、`skills_cli.py`（Skill 核验同步）
- **专题模块**：`organize.py` / `organize.js`（秘书简报整理）、`merge.py` / `merge.js`（未接手任务无损归并）、`ownership.py` / `rights.js` / `catalog.py` / `versions.js`（项目写权与版本索引）、`quota_guard.py` / `quota.js` / `limits.py` / `recovery.py`（可选额度读取与停派门槛）、`model_gear.py` / `gear.js`（可选档位策略视图）、`pin_win.py` / `pin.js`（独立窗口置顶）、`duty_archive.py`（只读历史档案查询）
- **新增 0.5.21 模块**：`desk.py`（当前会务视图）、`archive_room.py` / `shelf.py`（只读档案检索与月卡索引）、`current_entry.py`（唯一现行入口校验）、`prerequisites.py`（前置任务依赖）、`project_docs.py` / `project_docs.js`（项目文档系统）、`dispatch_status.py`（发出/接手双旗与只读对账）、`minimum_wake.py`（最小唤醒策略、单次预留账本与只读核销；无生产自动发送适配器）。
- **开源初始化与自检**：`init_board.py`、`member_hosts.py`、`selftest.py`

## 宿主能力边界（最小唤醒）

部分宿主 CLI 已支持读取账户或模型组额度与低档模型列表，但目前仍缺乏覆盖全部相关会话的发送前原子空闲守卫，也缺乏把额度计时启动归因到某次调用的事件。因此 `minimum_wake.py` 仅保留独立偏好开关、额度只读查看、单次预留与只读核销逻辑，不执行真实自动唤醒发送。

## 安全边界说明

- **仅绑定环回地址**：`127.0.0.1:0`，不监听局域网或公网接口。
- **CSRF 与来源防护**：每次启动随机生成 `X-Session` 令牌，严格校验 `Host`、`Origin` 与 `X-Session`。
- **内容安全策略**：`default-src 'self'`、`frame-ancestors 'none'`、`object-src 'none'`、`X-Content-Type-Options: nosniff`。
- **路径与符号链接防护**：`actions.child()` 禁止 `..` 穿越与符号链接逃逸。
- **非强身份认证**：成员名仅是本地协作流程标签，适合个人与受信任本机环境，不用于多租户不可信环境。
