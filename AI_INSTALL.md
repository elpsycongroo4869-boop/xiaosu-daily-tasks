# AI_INSTALL.md · 给 AI 助手的分步安装、配置与自检手册

> 适用场景：用户把本项目 GitHub 链接或本地解压目录交给你，希望你协助完成安装、目录配置、初始化、自检与启动。
> 产品：**小苏的每日任务**（`0.5.21-open-source-preview`，早期预览版 · **仅支持 Windows**）

## 执行前必守的安全红线

1. **最小权限原则**：仅向用户申请当前步骤确实需要的具体目录或命令权限；禁止请求广泛系统权限、管理员提权或关闭安全防护。
2. **绝不代替用户登录或付费**：本项目零新增收费 API，无需用户输入任何 API Key、密码或令牌。涉及账号登录、云盘安装、是否使用付费订阅，必须由用户本人决定与操作。
3. **绝不碰私人既有数据**：禁止扫描用户全盘、禁止猜测云盘盘符路径、禁止修改或删除用户未指定的既有目录。
4. **绝不跳验证、绝不编造成功**：任何一步失败、报错或缺少环境，立刻停在该步如实报告原文错误，不得假报「已安装/已通过」。
5. **不自动上传**：禁止替用户执行 `git push` 或把 `config.json`、共享任务库提交到任何远程仓库。
6. **在项目根目录执行**：下文全部命令默认当前工作目录为项目源码根目录。

---

## 第 1 步：检查操作系统与运行环境（只读）

**当前预览版仅支持 Windows + Python 3.11+**（文件锁依赖 Windows 标准库 `msvcrt`，macOS / Linux 尚未适配实测）。先运行只读检查：

```powershell
py --version
py -c "import sys; assert sys.platform == 'win32', f'当前预览版仅支持 Windows，检测到: {sys.platform}'; assert sys.version_info >= (3, 11), f'需要 Python 3.11+，当前: {sys.version}'; print('OK:', sys.executable, sys.version)"
```

- **通过标准**：输出 `OK:` 且为 Windows + Python `3.11+`。
- **若为 macOS / Linux / 云端 Linux 容器**：立即停在此步，向用户说明当前预览版仅支持 Windows，不要继续运行 `selftest.py` 或强行修改系统依赖。
- **若未安装或版本低于 3.11**：提醒用户从 Python 官网安装 3.11+（勾选 Add to PATH / py launcher）。

确认当前项目目录完整性与版本：

```powershell
py -B -X utf8 board.py --version
```

- **通过标准**：输出 `0.5.21-open-source-preview`。
- **说明**：本项目**无第三方 Python / npm 依赖**，不要执行 `pip install` 或 `npm install`。

---

## 第 2 步：让用户决定共享库位置与成员名（必须询问用户）

在写入任何数据前，先用简短语言请用户确认三件事：

1. **共享库目录路径**：例如 Google Drive 桌面版同步文件夹下的一个**空子目录**（如 `<用户选定的路径>\MyAIBoard`），或纯本地空目录。
2. **初始化方式**：
   - 是否添加 2 条完全匿名的示例任务便于首次体验（`--with-sample`）？
   - 或建立纯净空库？
3. **成员名与宿主映射**（可选，默认 `Dots,Codex,Gemini,Antigravity`，秘书为 `Dots`）。若使用自定义成员名，可通过 `--host-map` 指定对应宿主（PowerShell 下请用单引号包裹 JSON，如 `--host-map '{"Dots":"我的秘书","Codex":"开发"}'`），配置保存在共享库根目录 `00_成员宿主.json`。

> 提示：若用户已有 Google Drive，请提醒用户确认该目录处于本地已同步状态；不要替用户登录 Google 账号。

---

## 第 3 步：初始化共享库并保存本机配置

在用户明确确认目录后执行（替换 `<USER_BOARD_DIR>` 与可选成员名）：

```powershell
# 带匿名示例任务（推荐首次体验）
py -B -X utf8 init_board.py --root "<USER_BOARD_DIR>" --members "Dots,Codex,Gemini,Antigravity" --secretary "Dots" --with-sample --save-config

# 或者纯净空库
py -B -X utf8 init_board.py --root "<USER_BOARD_DIR>" --members "Dots,Codex,Gemini,Antigravity" --secretary "Dots" --save-config
```

- **通过标准**：返回 JSON，包含 `root`、`members`、`secretary`、`created` 与 `config_saved`。
- **安全核查**：确认 `config.json` 已被 `.gitignore` 忽略。

---

## 第 4 步：运行干净隔离自检

```powershell
py -B -X utf8 selftest.py
```

`selftest.py` 全程在临时目录运行，**不触碰用户的共享库**，自动验证空库/示例库初始化、未初始化报错、`XIAOSU_BOARD_ROOT` 定位、环回 HTTP/CSP/CSRF 防伪、轻量变更检查、`relay.py` 接力闭环、秘书整理视图、议题归档、路径穿越防护、Skill/额度中性默认、离线降级、`00_成员宿主.json` 自定义宿主映射与 `Codex` 成员名支持，以及 `0.5.21` 新增的 `claim-check`、前置依赖、项目文档、发出/接手双旗与未关联旧回执、会务/档案按需读取、最小唤醒账本隔离逻辑与版本入口校验。

- **通过标准**：输出 JSON 中 `passed == total_checks`，退出码 `0`。
- **若任意项失败**：停止后续步骤，贴出完整报错交给用户。

---

## 第 5 步：只读核验用户刚初始化的共享库

```powershell
py -B -X utf8 room.py --root "<USER_BOARD_DIR>" inbox --who "Dots"
```

- **通过标准**：
  - 退出码 `0`，输出合法 JSON，`issues` 为空数组 `[]`。
  - 若使用了 `--with-sample`：因 2 条示例任务的负责人分别是 `Codex` 与 `Gemini`，秘书 `Dots` 的 `room.py inbox` 中 **`tasks` 为 `[]` 是正常现象**，应在 **`reviews`** 中看到 1 条示例待拍板简报。
  - 如需同时查看全部 2 条示例任务，可运行：
    ```powershell
    py -B -X utf8 relay.py --root "<USER_BOARD_DIR>" inbox --who "Dots"
    ```
  - **无本机额度 CLI 提示**：未配置桌面 CLI 时，`relay.py ready` 会返回空数组 `[]`，手工接单请直接使用 `relay.py claim`（勿加 `--strict-quota`）。

---

## 第 6 步：启动白板并交付给用户

方式 A（桌面窗口模式，推荐 Windows 日常使用）：
双击项目目录内的 `打开小苏的任务白板.cmd`（已含 `-X utf8`、`pyw`/`py`/`python` 回退与缺失提示）。

方式 B（命令行服务模式，适合验证与无桌面快捷方式环境）：
```powershell
py -B -X utf8 board.py --serve
```
启动后会输出类似 `http://127.0.0.1:xxxxx/` 的本机地址，由用户在浏览器打开即可。

> 若需要验证服务退出：关闭浏览器窗口或按 `Ctrl+C` 停止 `board.py --serve`，无常驻后台残留。

---

## 第 7 步：向用户清晰交付

用简洁中文向用户汇报以下 5 项（**不要刷屏日志**）：
1. 实际安装的程序版本（`0.5.21-open-source-preview`）与程序路径
2. 用户选定的共享库路径、成员/秘书列表及宿主映射
3. 自检实际通过项数与是否已成功启动本地白板
4. 下一步怎么用（参考 [`使用说明.md`](使用说明.md)、[`团队接力.md`](团队接力.md) 与 [`AI_GUIDE.md`](AI_GUIDE.md)）
5. 如实说明当前早期预览边界：
   - 仅支持 Windows + Python 3.11+（macOS / Linux 尚未适配）
   - 作者的 Dots 已分别实测能代用户叫醒并派工给 Codex、Antigravity、Gemini；执行 AI 完工后主动唤醒 Dots 尚未实现，所以秘书每半小时回查再安排下一棒。新用户需要配置并验证自己的宿主访问，有权限时由秘书操作、无需用户逐窗传话。白板自身未内建通用发送器；最低额度自动唤醒是另一个未完成的附加功能。
   - 网页路线与其他平台尚未完整实测
   - 额度自动实读仅在用户本机已安装并登录对应 CLI 时可用，否则显示「未知」且不影响手动协作
   - 成员名为协作标签，非强加密认证；仅限本机 `127.0.0.1` 使用
