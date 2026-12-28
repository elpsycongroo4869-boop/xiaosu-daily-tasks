# CHANGELOG

## 2026-12-28 · 首页快速入口（程序版本不变）

- 新增四个本地 SVG 徽章：免安装界面预览、请 AI 帮我安装、一键下载公开源码 ZIP、新手指南；新增可直接复制给 AI 的安装请求。仅更新公开文档和静态资源。

## 2026-12-28 · 公开 0.5.21 文档澄清（程序版本不变）

- 明确区分白板自身功能、作者已真实验证的 Dots 宿主代派单，以及未产品化的内建自动发送、即时唤醒与最小额度唤醒。
- 在 README、AI_GUIDE、AGENTS、AI_INSTALL 中说明：作者已分别联调三种执行宿主；其他人需独立接入和验真，不默认要求用户手工转发每棒指令，也不保证安装即具备通用自动化。进一步用方向明确的描述：秘书 → 执行 AI 已分别实测，执行 AI 完工 → 即时唤醒秘书未实现，半小时回查是替代方案。仅修订文档。

## `0.5.21-open-source-preview`（公开早期预览更新 · 仅限 Windows）

基于公开 `0.5.16` 文档基线与现行功能基线三方合并，保持全部通用宿主（`Dots / Codex / Gemini / Antigravity`）、自定义 `--host-map`、纯公开文档与 MIT 许可（**小苏的每日任务团队**），无私人路径/昵称/数据/旧脚本/历史索引。

### 新增功能移植（核心仍为回合制、零新增付费 API）
- **会务与档案室按需读取**：新增 `desk.py`、`archive_room.py`、`shelf.py`、`current_entry.py`，默认扫描与历史归档正文分离，支持显式按项目/任务号/议题号/月份检索与月卡读取。
- **前置任务依赖**：新增 `prerequisites.py` 与 `relay.py prerequisites` / `--requires`，前置未完成时阻止误接手与自动续跑。
- **项目文档系统**：新增 `project_docs.py` 与 `project_docs.js`，在任务详情与成员卡按需展示关联项目文档。
- **发出与接手双旗对账**：新增 `dispatch_status.py` 与 `relay.py claim-check` / `dispatch-record` / `dispatch-status`，`claim` 回执绑定 `claim_base_version` 与 `claim_task_file`，防旧回执误关联；重载与断线全程只读零写入。
- **最小唤醒偏好与账本**：新增 `minimum_wake.py` 与四个窗口独立开关（默认关闭）。仅保存偏好、只读查看额度并验证单次预留/核销逻辑；**因缺少跨会话原子空闲守卫与计时启动归因，自动唤醒发送继续停用**。

### 新手体验与界面修复
- **平台边界明确**：在 `README.md`、`AI_INSTALL.md`、`AI_GUIDE.md`、`AGENTS.md` 明确标注当前仅支持 Windows + Python 3.11+，安装第 1 步增加 `sys.platform == 'win32'` 检查。
- **修正安装第 5 步验收标准**：说明 `--with-sample` 后秘书 `Dots` 的 `room.py inbox` 中 `tasks` 为 `[]` 属正常，待拍板位于 `reviews`（共 1 条），查看全部 2 条示例任务用 `relay.py inbox`。
- **启动脚本改进**：`打开小苏的任务白板.cmd` 补齐 `-X utf8`、`pyw` / `py` / `python` 回退及未安装 Python 提示。
- **无 CLI 手工协作说明**：明确未安装本机额度 CLI 时 `relay.py ready` 为空、`--strict-quota` 会拦截，手工接单请用 `inbox` 与普通 `claim`。
- **双旗前端细节修复**：当存在新版发送观察且命中未关联旧回执/错版本回执时，不再亮满绿灯，明确提示「该回执未关联本次派单版本，仅作历史接单参考」；将 `unconfirmed` 纳入只读核对轮询并给出超时提示。
- **命令行细节**：`README.md` 与 `AI_INSTALL.md` 的 `--host-map` 示例改为 PowerShell 友好的单引号写法，并补充源码根目录运行前提。
- **自检扩展**：`selftest.py` 扩展至 25 项，覆盖上述全部新增模块与双旗/旧回执隔离回归；公开版仍明确标注早期预览、自动新任务发送未产品化。


## 2026-12-28 · 公开 0.5.16 预览文档补充（程序版本不变）

- **界面演示**：增加三张来自公开版、使用独立匿名演示数据的真实界面截图；不代表实时自动化已验证。
- **README**：明确低成本回合制协作、秘书整理人类自然语言、统一共享 Markdown、移动端指挥的条件、各 AI 接力示例与现有功能边界。
- **AI 专用理解说明**：新增 [AI_GUIDE.md](AI_GUIDE.md)，在 AGENTS.md 与 README.md 中引导 AI 先理解项目目的、角色、状态、真实回执及已知限制，再按安装/接力手册操作。
- **版本日志约定**：后续公开增量按真实完成、修复、测试与未解决边界记录；不会将私人候选当作正式公开发布。
- 本次仅修改文档和截图，公开代码仍为 `0.5.16-open-source-preview`；自动新任务提交仍未完整产品化。

## `0.5.16-open-source-preview`（公开早期预览候选）

- **公开品牌统一**：对外产品名称统一为 **小苏的每日任务**。
- **通用宿主身份与可自定义映射**：
  - 默认成员与秘书改为通用宿主名：`Dots`（秘书）、`Codex`、`Gemini`、`Antigravity`。
  - 新增 `member_hosts.py` 与 `00_成员宿主.json`，支持通过 `init_board.py --host-map` 将自定义显示名显式绑定到四个宿主之一，前后端头像、额度实读、恢复队列、快捷路由与档位建议全部经由宿主映射解耦。
  - 保留全部 4 枚原创内联动物徽章，按绑定宿主自动匹配。
  - 移除运行角色、路由、配置、示例与文档中残留的旧成员昵称。
- **许可证正式化**：经项目所有者确认，正式采用 MIT 许可证，版权署名 **小苏的每日任务团队**（移除草案标记）。
- **README 补充**：明确早期预览定位（核心链路打通但尚不完整，自动发送未产品化、网页路线及其他平台未实测），并新增《为什么需要一个 AI 秘书？》创作初衷说明。
- **自检升级**：`selftest.py` 扩展至 19 项，覆盖默认/自定义宿主映射、`recovery.py` 宿主路由、`model_gear.py` 宿主能力与联动降额、`actions.py` 允许 `Codex` 成员名、MIT 许可与 README 声明校验。

## `0.5.15-open-source-preview`（首个开源预览候选）

派生自内部已核验基线，仅做隐私擦除、安全通用化与开源发布包装：
- 移除内部历史/试验说明文档及绑定私人会话指纹、硬盘路径的单次联调脚本。
- 移除硬编码的私人云盘绝对路径，改为 `--root` → `XIAOSU_BOARD_ROOT` → `config.json` → 上级已初始化目录 → 本地占位路径。
- 所有成员双窗口额度门槛默认统一为「待配置」。
- 新增 `README.md`、`AI_INSTALL.md`、`AGENTS.md`、`ARCHITECTURE.md`、`THIRD_PARTY_AND_LICENSES.md`、`SECURITY.md`、`.gitignore`、`requirements.txt`、`config.example.json`、`init_board.py` 与 `selftest.py`。
