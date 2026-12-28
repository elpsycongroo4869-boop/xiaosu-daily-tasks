# THIRD_PARTY_AND_LICENSES.md · 依赖与素材来源核验

> 核验版本：`0.5.16-open-source-preview`

## 1. 运行时与第三方包依赖

- **Python 依赖**：**0 个第三方 PyPI 包**。全部后端代码仅使用 Python 3.11+ 标准库（`argparse`、`collections`、`contextlib`、`ctypes`、`datetime`、`difflib`、`functools`、`hashlib`、`http.server`、`json`、`msvcrt`、`os`、`pathlib`、`re`、`secrets`、`shutil`、`stat`、`subprocess`、`tempfile`、`threading`、`time`、`urllib`、`uuid`、`webbrowser`）。
- **JavaScript / CSS 依赖**：**0 个 npm 包、0 个外部 CDN**。前端全部为原生 ES JavaScript 与 CSS，无打包器依赖。
- **可选本机外部软件（用户自行安装与登录，本仓库不包含）**：
  - Microsoft Edge / Google Chrome（仅用于独立应用窗口启动，缺失时自动回退系统默认浏览器）
  - Google Drive Desktop（或其他你自选的本地文件夹同步软件）
  - 可选的本机 CLI 额度实读工具（未安装时优雅降级显示「未知」，绝不报错或联网收费）

## 2. 图形、图标与纹理素材来源核验

| 文件 | 内容 | 来源与授权状态 |
| :--- | :--- | :--- |
| `moon.svg` | 301 字节几何地平线/日出图标 | 本项目原创内联 SVG，无第三方素材 |
| `icons.js`（UI 图标 `marks`） | 30 个极简几何线条图标 | 本项目原创内联 SVG 路径，无外部图标库（未引入 Lucide / FontAwesome 等） |
| `icons.js`（成员徽章 `portrait`） | 4 个简约几何动物头像 SVG（按 `Dots` / `Codex` / `Gemini` / `Antigravity` 宿主映射） | 本项目原创内联 SVG，随项目 MIT 许可发布 |
| `style.css`（`--fibre`） | 纸张纤维噪声纹理（`data:image/svg+xml`） | 本项目内联 `<feTurbulence>` 滤镜生成，零位图文件 |
| 字体引用 | `Georgia`、`"Times New Roman"`、`Consolas`、`"Noto Sans SC"` 等系统/回退字体名 | **未随包分发任何字体文件**，亦无 Google Fonts / 外链 `@import`，仅使用用户系统已装字体或浏览器默认回退字体 |

## 3. 本项目许可证

- `LICENSE` 采用 **MIT License**，版权署名：**小苏的每日任务团队**（`Copyright (c) 2026 小苏的每日任务团队`）。
