# 墨阅 · MoYue Reader

一款面向 Windows 的本地小说阅读器。暖纸色的书架、沉浸式阅读页，支持 TXT / EPUB / PDF、扫描版 PDF 内置 OCR、自动章节识别、中文编码识别、书签、全文搜索和丰富的排版设置。完全离线，不收集任何阅读数据。

![书架](docs/screenshots/library.png)

![阅读页](docs/screenshots/reader.png)

![PDF 阅读](docs/screenshots/pdf.png)

![OCR 阅读](docs/screenshots/ocr-book.png)

![注释侧栏](docs/screenshots/notes.png)

![助读文字](docs/screenshots/auxiliary.png)

![原文件管理](docs/screenshots/files.png)

## 功能

- **本地书架**：导入 TXT / EPUB / PDF，支持拖拽文件、搜索书名作者、最近阅读、阅读进度、继续阅读。
- **书籍信息**：自动读取书名、作者、封面；可以手动修改书名/作者、更换封面、在文件夹中定位原文件。
- **章节识别**：TXT 自动识别「第 X 章 / 卷 / 回 / 序章 / 楔子 / 番外」等标题，卷/部与章生成两级目录；无章节文件会按长度智能分段。EPUB 支持 EPUB2 / EPUB3 目录结构与封面。PDF 支持自带目录（书签）、元数据与首页封面，并自动清理页眉、页脚、页码；没有目录时按标题和字号识别章节。
- **扫描版 PDF OCR**：导入没有文字层的 PDF 时，提示使用内置中文 OCR；识别后自动生成带章节和封面的 EPUB 加入书架。全程本机离线运行，显示逐页进度，可随时取消。
- **自动注释**：识别章节末尾的「注释」区，把正文中的 `(1)`、`[2]`、`①` 等标记变成可点击链接；右侧注释栏列出注释全文，点击注释条目可回到正文标记；`Ctrl+Shift+N` 或顶栏注释按钮打开。
- **助读文字区分**：OCR 自动识别页脚横线下方的说明/助读段落；阅读页在助读文字上方绘制两端完整的横线，并缩小字号。
- **中文编码**：自动识别 UTF-8、GBK/GB18030、Big5、UTF-16（含 BOM 与无 BOM 情况）。
- **阅读体验**：5 套主题（米黄 / 素白 / 护眼 / 夜间 / 墨黑）、内置霞鹜文楷、系统字体选择、字号、行距、段距、版心宽度、两端/左对齐。
- **目录 / 搜索 / 书签**：章节目录可过滤，TXT 的卷/部与章按层级缩进；全书或当前章搜索，点击结果跳到原文并高亮；阅读位置一键加书签，书签页可回跳和删除。
- **原文件管理**：左侧「原文件」页列出每本书的源文件，可阅读、定位、复制路径、重新关联或从书架移除；OCR 书会分别记录原 PDF 和生成的阅读副本。
- **进度记忆**：自动记住每本书的章节与章节内位置，继续阅读时精确恢复。
- **沉浸阅读**：全屏、极简工具栏、键盘快捷键、Ctrl+滚轮调字号、空格翻页。
- **本地优先**：书库文件保存在 `%LOCALAPPDATA%\MoYueReader`，小说原文件不会被移动或修改。

## 快捷键

| 操作 | 快捷键 |
| --- | --- |
| 全书搜索 | `Ctrl+F` |
| 添加书签 | `Ctrl+B` |
| 目录 | `Ctrl+T` |
| 阅读设置 | `Ctrl+,` |
| 下一章 / 上一章 | `Ctrl+→` / `Ctrl+←` |
| 下一页 / 上一页 | `Space` / `Shift+Space` |
| 字号增减 | `Ctrl+=` / `Ctrl+-`，或 `Ctrl+滚轮` |
| 全屏 | `F11` |
| 回到书架 | `Ctrl+W` / `Alt+←` |
| 书库搜索 | `Ctrl+F`（在书架页） |
| 导入书籍 | `Ctrl+O` |

## 运行

发布版是绿色免安装文件夹。解压后双击 `墨阅\墨阅.exe` 即可。

> 请保持文件夹完整：`_internal` 是 Qt/Python 运行库，不能只单独拷贝 `墨阅.exe`。整个 `墨阅` 文件夹约 120 MB，可以放到任意位置（含 U 盘）。

首次启动会放入一本原创示例小说《山海夜行》，可以在书架里直接阅读或删除。

Windows 可能会对未签名程序显示 SmartScreen 提示：点击「更多信息」→「仍要运行」。程序不联网、不需要安装任何运行库。

数据目录：`%LOCALAPPDATA%\MoYueReader`

- `library.json`：书架与进度
- `bookmarks.json`：书签
- `settings.json`：主题与排版
- `covers/`：封面缓存
- `samples/`：示例小说副本

如果默认目录因权限原因无法写入，程序会自动迁移到可写目录（优先是程序文件夹中的 `墨阅数据`），并在「设置」页显示实际位置。保存失败不会再弹出技术错误，也不会打断阅读。

## 从源码构建

环境：Windows 10/11、Python 3.13。

```powershell
# 安装依赖（PySide6 + PyInstaller）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 测试
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# 构建绿色版（PyInstaller）
.\build.ps1

# 如果 PowerShell 执行策略阻止脚本：
powershell -ExecutionPolicy Bypass -File .\build.ps1

# 或者手动执行
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean moyue_onedir.spec
```

产物在 `dist\MoYueReader\`，运行其中的 `MoYueReader.exe`。`build.ps1` 还会把运行库、说明文档和字体许可整理到 `release\墨阅\`，并生成可分发的 zip。

也可以不打包直接运行：

```powershell
.\.venv\Scripts\python.exe run_moyue.py
```

### 项目结构

```
app/
  main.py           应用入口、单文件资源定位、示例书
  main_window.py    主窗口、侧栏、页面调度
  library.py        书架
  bookmarks_page.py 书签页
  reader.py         阅读页、排版、进度、快捷键
  reader_panels.py  目录/阅读设置/搜索
  dialogs.py        书籍信息、全局设置
  parsers.py        TXT/EPUB/PDF 解析、编码检测、章节切分
  notes.py          注释识别、标记匹配与正文拆分
  ocr.py            扫描版 PDF 的本地 OCR、分章与 EPUB 生成
  storage.py        本地 JSON 持久化
  theme.py          5 套主题与图标
  widgets.py        卡片、封面、布局等组件
assets/             图标与内置霞鹜文楷字体
samples/            原创示例小说
tests/              核心单元测试
tools/              截图验证与开发辅助脚本
```

## 说明与边界

- EPUB 目前提取文字与封面，不渲染正文内嵌图片（小说正文通常不受影响）。
- PDF 优先直接提取文字层；扫描版 PDF 会提示使用内置 OCR，速度约为每页数秒，页数多时需要等待。加密 PDF 暂无法打开。
- OCR 结果以 EPUB 形式保存，识别质量受扫描清晰度、版式和字体影响，可能有个别错字。
- 不直接支持 MOBI / AZW3；可以先转换为 EPUB 或 TXT。
- 带 DRM 的电子书无法打开。
- 书籍路径被移动后，书架会提示「文件已移动」；需要重新导入或把文件移回原位置。
- 无网络功能，不使用云同步。

## 字体与第三方组件

- 内置字体：**霞鹜文楷 LXGW WenKai**，SIL Open Font License 1.1。许可全文见 `assets/fonts/OFL.txt`。
- Qt for Python / PySide6：LGPLv3。
- PyMuPDF / MuPDF：AGPL-3.0 或商业许可（本构建使用 AGPL；重新分发时请遵守其条款或购买商业许可）。
- RapidOCR（OCR 引擎）：Apache-2.0；PP-OCR 中文模型：Apache-2.0。
- ONNX Runtime：MIT；OpenCV：Apache-2.0。
- PyInstaller：GPL-2.0-or-later，附带 bootloader exception。
- 图标为为本项目绘制的线性图标，部分造型参考 Lucide（ISC）。

示例小说《山海夜行》为本项目原创文本，仅用于演示阅读器功能。

## License

Copyright (C) 2026 zhangyufu12356-cpu.

This project is licensed under the **GNU Affero General Public License v3.0**. See [LICENSE](LICENSE) for the full text.

Because the application bundles PyMuPDF (AGPL/commercial dual license), redistributing the combined application requires compliance with the AGPL or a commercial PyMuPDF license. Third-party notices and font licenses are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [LICENSES](LICENSES/).

## 版本记录

见 [CHANGELOG.md](CHANGELOG.md) 和 [完整版本迭代记录](docs/HISTORY.md)。当前发布版本为 **1.4.0**。

