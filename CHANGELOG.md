# CHANGELOG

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
