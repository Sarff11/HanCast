<p align="center">
  <a href="README.md"><img src="https://img.shields.io/badge/README-CN-blue?style=flat-square&logo=github" alt="中文"></a>
  <a href="README_en.md"><img src="https://img.shields.io/badge/README-EN-blue?style=flat-square&logo=github" alt="English"></a>
</p>

<p align="center">
  <img src="src-tauri/icons/icon.png" width="120" alt="HanCast Logo">
</p>

<h1 align="center">HanCast</h1>

<p align="center">
  <strong>跨平台无线投屏与接收端应用</strong>
</p>

<p align="center">
  开源跨平台投屏工具 — 拖拽文件到电视，手机投屏到电脑，一步到位。
</p>

## 无线选集与连续播放

这是 [HanCast 上游项目](https://github.com/lanzeweie/HanCast) 的功能分支 `feature/wireless-episodes-player`。手机投给电脑时可以用播放器选集、跳过片头片尾和临时加速。电脑投给电视时，可以按队列播放多个本地文件或分 P 视频。

**下载 v0.3.2 测试版**　[Windows 播放器插件 ZIP](https://github.com/Sarff11/HanCast-Xiaoshizi/releases/download/v0.3.2/HanCast-Player-Plugin-v0.3.2.zip) · [可选 Android 模块 v0.3](https://github.com/Sarff11/HanCast-Xiaoshizi/releases/download/v0.3.2/HanCast-Xiaoshizi-v0.3.apk) · [发布说明和校验值](https://github.com/Sarff11/HanCast-Xiaoshizi/releases/tag/v0.3.2)

[安装 Windows 插件](#player-install) · [可选手机模块](https://github.com/Sarff11/HanCast-Xiaoshizi) · [快捷键与排错](#controls) · [播放队列使用说明](docs/播放队列使用说明.md)

| 你想做什么 | 需要安装什么 |
| --- | --- |
| 在电脑上长按方向键加速、设置片头片尾、回看本次已投过的集数 | Windows 版 HanCast 和本分支的播放器插件 |
| 小柿子只投一次，电脑列出已更新的剧集并自动切集 | 在上面的基础上，加装 Python 3.11 和[可选的 Android 模块](https://github.com/Sarff11/HanCast-Xiaoshizi) |
| 从电脑向电视投送多个文件或分 P 播放队列 | 需要运行本分支的完整应用，见下方[开发者快速开始](#开发者快速开始) |

<p align="center">
  <img src="docs/images/episode-picker.png" width="392" alt="电脑选集菜单，当前播放第 2 集，共 7 集，手机已连接，自动连播已开启">
</p>

### 先看懂这两个数字

- **已投 N 集** 表示播放器收到了 N 集的地址。普通 DLNA 下，如果手机只传了第 2 集，电脑只能显示这一集。想连续播 2、3、4 集，可先在手机依次投送三集，每次等「本次已投」提示，再回到第 2 集。
- **共 N 集** 和绿色的「手机已连接」表示手机模块已返回更新集数。上图中手机只投了第 2 集，页面显示更新至第 7 集，电脑就能列出 01～07。每次切集时仍由小柿子投送，请保持手机亮屏、解锁并留在投屏页。

<a id="player-install"></a>

## 安装 Windows 播放器插件

已安装带 MPV 的 Windows 版 HanCast，可以直接加装插件，无需编译完整应用。下方的插件 ZIP 需要配合 HanCast 使用。

### 第一步，找到播放器目录

1. 如果电脑上还没有 HanCast，先从 [上游发布页](https://github.com/lanzeweie/HanCast/releases/latest) 安装带 MPV 的 Windows 版本。建议使用可以正常写入安装目录的版本。
2. 在同一家庭网络中试投一集，确认电脑能正常播放。找不到安装路径时，可以在任务管理器中对本次播放的 `mpv.exe` 选择「打开文件所在的位置」。
3. 记下位置，停止投屏，从托盘彻底退出 HanCast。进入刚才的 `mpv.exe` 所在目录，再打开 `portable_config\scripts`。缺少 `scripts` 时可以自己新建。

### 第二步，复制插件

1. [下载 Windows 播放器插件 ZIP](https://github.com/Sarff11/HanCast-Xiaoshizi/releases/download/v0.3.1/HanCast-Player-Plugin-v0.3.1.zip) 并完整解压。日常安装只需这个小包。使用分支源码时，插件位于 [`hancast-backend/mpv_scripts`](hancast-backend/mpv_scripts)。
2. 把解压后的整个 **`hancast_xsz` 文件夹**复制到上一步的 `scripts` 下。升级前先把旧文件夹备份到 `scripts` 之外。
3. 对照下面的结构检查位置。确认没有多套一层 `hancast_xsz`，不要把整个项目放进 `scripts`。

```text
mpv/
├── mpv.exe
└── portable_config/
    └── scripts/
        └── hancast_xsz/
            ├── main.lua
            ├── panel.lua
            ├── panel_draw.lua
            ├── panel_speed.lua
            ├── queue.lua
            ├── remote.lua
            └── controller.py
```

### 第三步，验证是否生效

重新打开 HanCast。从手机投送片名带「第 02 集」这类数字集号的电视剧。鼠标移到视频底部，在进度条下方的控制栏点击 **选集**，或者直接按 **F7**。看到剧集网格和「播放设置」即可。普通单片按 F7 会进入长按倍速设置。

![底栏选集按钮和剧集菜单，使用模拟剧集演示](docs/images/player-controls-v0.3.1.png)

**只需普通 DLNA 的用户到这里就完成了。** 插件默认不使用 ADB。源码中的 `bridge.py` 仅供旧版测试模式使用，发布的插件 ZIP 不包含它。

### 可选，连接小柿子手机模块

1. 在电脑为当前用户安装 Python 3.11。插件默认寻找 `%LOCALAPPDATA%\Programs\Python\Python311\python.exe`。可在资源管理器中打开 `%LOCALAPPDATA%\Programs\Python\Python311`，检查文件夹里是否有 `python.exe`。只需 Python 标准库。
2. 手机需要 Android 14 或以上版本及支持传统模块的 LSPosed。[下载手机模块 APK](https://github.com/Sarff11/HanCast-Xiaoshizi/releases/download/v0.3.1/HanCast-Xiaoshizi-v0.3.apk)，按[安装与配对说明](https://github.com/Sarff11/HanCast-Xiaoshizi#pairing)启用模块，作用域只勾选小柿子。
3. 在电脑运行 `ipconfig`，找到当前网络的 IPv4 地址。手机桌面打开「HanCast 选集 → 打开连接设置」，填入**电脑地址**，点「允许并记住」，同时记下弹窗中的**手机地址**。
4. 在小柿子投一集，保持投屏页在前台。电脑点「选集 → 播放设置 → 手机选集」，输入**手机地址**并回车。几秒后检查是否出现「共 N 集」和「手机已连接」。
5. 地址没有变化时，以后直接投一集即可。日常使用不需要 USB 数据线、无线调试或系统无障碍服务。

手机模块只按来源局域网 IPv4 地址限制访问，连接没有加密身份验证。仅在可信家庭网络中使用，不要将 TCP 49236 端口映射到公网。投屏页无法显示总集数、手机锁屏、切入后台、缺集或应用界面变化时，选集可能受限。

<a id="controls"></a>

## 快捷键与常见问题

以下操作适用于电脑插件 v0.3.2。已安装 v0.3 或 v0.3.1 的用户只需更新电脑插件，手机模块保持原样。

| 操作 | 方法 |
| --- | --- |
| 打开选集 | 点「选集」或按 **F7**，用方向键或输入集号定位，Enter 确认。滚轮或 Page Up / Page Down 翻页 |
| 开关自动连播 | 「选集 → 自动连播」或 **F8**，默认开启 |
| 上一集 / 下一集 | **Shift + F7** / **Shift + F8** |
| 点按方向键 | **← 后退 5 秒**，**→ 快进 5 秒**。选集菜单打开时用于移动焦点 |
| 临时快退 / 快进 | 播放时按住 **←** 满 0.3 秒按倍率重复后退，按住 **→** 满 0.3 秒按倍率重复前进。松开立即停止 |
| 调整长按倍率 | 「选集 → 播放设置 → 长按倍速」，可选 1.25～4 倍。日常播放速度仍可通过控制条调整 |
| 跳过片头片尾 | 点底部的跳过按钮，或在「播放设置」里按剧名保存时长。片尾填写距结束的秒数，自动跳片尾需开启自动连播 |
| 收起或返回 | 按 **Esc** 返回，点右上角的 × 关闭。菜单打开时方向键用于选项导航 |

- **没有选集按钮**。底部按钮与 ModernZ 控制栏配合使用。先用带数字集号的电视剧按 F7 测试，再检查 `main.lua` 路径、播放器版本及是否已彻底退出并重启 HanCast。
- **只能选一集**。普通 DLNA 只能使用已经收到的地址。已装模块时，请确认投屏页仍在前台，没有被弹窗或「全部剧集」列表遮挡。检查两端地址，再点「播放设置 → 手机选集 → 重新读取剧集」。
- **更新或卸载**。退出 HanCast 后备份 `hancast_xsz`。升级时保留 `skips.json`、`hold-speed.txt` 和 `phone-ip.txt`，分别对应片头片尾、长按倍率和手机地址。要卸载时将插件目录移出 `scripts`，重开 HanCast。手机模块另按[停用说明](https://github.com/Sarff11/HanCast-Xiaoshizi#remove)操作。

更多细节见[连续播放说明和验证范围](docs/播放队列使用说明.md)。

---

## HanCast 项目介绍

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%2F11-blue?logo=windows" alt="Windows">
  <img src="https://img.shields.io/badge/License-GPL--3.0-green" alt="License">
</p>

<p align="center">
  <a href="https://apps.microsoft.com/detail/9nk1xwpg6hd5?launch=true&mode=mini">
    <img src="https://get.microsoft.com/images/en-us%20dark.svg" alt="Microsoft Store" height="48">
  </a>
</p>

<p align="center">
  <img src="docs/images/HanCast-Chinese.png" alt="HanCast - 一个应用，连接所有屏幕" width="100%">
</p>

<p align="center">
  <img src="docs/images/screenshot-windows.png" alt="HanCast Windows 界面预览" width="100%">
</p>

---

## 功能特性

### 发送投屏

拖拽文件或粘贴链接，选择设备，一键投屏。

| 媒体源 | 操作 | 示例 |
|--------|------|------|
| **本地文件** | 拖拽视频 / 音频 / 图片到窗口 | `.mp4` `.mp3` `.jpg` |
| **网络链接** | 粘贴 HTTP / HTTPS 直链 | `https://example.com/video.mp4` |
| **B站视频** | 粘贴 B站链接，自动解析取流 | `bilibili.com/video/BV...` |
| **剪贴板** | 复制链接后直接粘贴 | — |

### 接收投屏

![接收投屏预览](docs/images/cast-preview.png)

电脑化身 DLNA 接收端。手机上爱奇艺、B站等 App 的投屏按钮，点一下就能在电脑大屏上播放。

- 底层搭载 MPV 播放器，几乎支持所有媒体格式
- 接收到投屏请求时自动启动播放，能够记住上次窗口位置跟大小

### 投屏控制

![投屏控制面板](docs/images/cast-control.png)

投屏启动后，点击设备卡片打开控制面板：

- 实时预览媒体封面与标题
- 音量调节+进度调节
- 一键停止投屏
#### 多设备投屏控制

![投屏控制](docs/images/back.png)

- 可以同时给不同设备投屏，并且保持控制器状态  

### 投屏安全

![新设备投屏确认弹窗](docs/images/cast-confirm.png)

- **投屏确认** — 未知设备投屏时弹窗确认，防止误投
- **超时自动拒绝** — 15 秒内未操作则自动拒绝（时长可配置）
- **信任管理** — 支持「允许一次」或「始终允许」，信任设备下次不再询问

## 下载应用

  | 平台 | 链接 |
  |------|------|
  [GitHub Releases](https://github.com/lanzeweie/HanCast/releases/latest) | [https://github.com/lanzeweie/HanCast/releases/latest](https://github.com/lanzeweie/HanCast/releases/latest)
  [Gitee Releases](https://gitee.com/buxiangqumingzi/han-cast/releases/latest) | [https://gitee.com/buxiangqumingzi/han-cast/releases/latest](https://gitee.com/buxiangqumingzi/han-cast/releases/latest)
---

## 开发者快速开始

本分支基于上游提交 [dacdf15](https://github.com/lanzeweie/HanCast/commit/dacdf15c82dc18260060444679750e609e46ac93)。默认克隆下面的分支即可编译电脑应用。仅需要开发手机模块或运行跨端协议测试时，再从仓库根目录执行以下命令。

```bash
git submodule update --init android-episodes
```

`android-episodes/` 指向独立仓库 [HanCast-Xiaoshizi](https://github.com/Sarff11/HanCast-Xiaoshizi) 的指定提交。普通 ZIP 下载不包含子模块源码。

### 前置依赖

| 依赖 | 版本 | 说明 |
|------|------|------|
| [Node.js](https://nodejs.org/) | >= 18 | 前端构建 |
| [Rust](https://rustup.rs/) | 最新 stable | Tauri 构建 |
| [Python](https://python.org/) | >= 3.11 | 后端运行 |
| [uv](https://docs.astral.sh/uv/) | 最新 | Python 包管理（推荐） |
| [MPV](https://mpv.io/) | 任意 | 接收投屏需要，发送投屏可选 |

### 安装与运行

```bash
# 克隆仓库
git clone --branch feature/wireless-episodes-player https://github.com/Sarff11/HanCast.git
cd HanCast

# 安装依赖
npm install
cd hancast-backend && uv sync && cd ..

# 启动开发模式（前端 + Rust + Python 一键启动）
npm run tauri dev
```

**仅前端开发**（浏览器 mock 模式，无需 Python / Rust）：

```bash
npm run dev
# 浏览器访问 http://localhost:1420
```

**仅 Python 后端调试**：

```bash
cd hancast-backend
uv run python -m hancast_sidecar.main
```

### 生产构建

Windows 发布包由 `打包资源/windows-build.ps1` 一次产出：Nuitka 编译 Sidecar → Tauri 编译 exe → 汇总绿色包 → Inno Setup 安装包 → 可选 MSIX。

```powershell
cd 打包资源
.\windows-build.ps1
```

产物在 `打包资源\dist\`：绿色包在 `win-x64\HanCast\`，安装包与 MSIX 在 `packages\`。参数与依赖见 [打包资源/PACKAGING.md](打包资源/PACKAGING.md)。

只需要一个可执行文件（不打安装包）时：

```bash
cargo tauri build --no-bundle
```

> ⚠️ 直接运行 `hancast.exe` 会闪退 — 它依赖 Python Sidecar。开发测试请用 `npm run tauri dev`。

---

## 技术架构

```
┌─────────────────┐     invoke()     ┌─────────────────┐
│  Vue 3 前端      │ ──────────────→ │  Rust Tauri      │
│  (WebView)       │ ←────────────── │  (SidecarManager)│
└─────────────────┘     Promise      └────────┬────────┘
                                              │ stdin/stdout JSON
                                              ▼
                                     ┌─────────────────┐
                                     │  Python Sidecar  │
                                     │  (DLNA/SSDP/MPV) │
                                     └─────────────────┘
```

| 层级 | 技术 | 职责 |
|------|------|------|
| 前端 | Tauri 2.0 + Vue 3 + TypeScript + Pinia | UI 渲染、用户交互、状态管理 |
| 桥接 | Rust (Tauri Commands) | 进程管理、Sidecar 生命周期、IPC |
| 后端 | Python 3.11+ (Sidecar) | DLNA 协议、SSDP 发现、媒体服务 |
| 播放器 | MPV (外部依赖) | 媒体播放、IPC 控制 |

前端通过 Tauri `invoke()` 调用 Rust 命令，Rust 通过 stdin/stdout JSON 与 Python Sidecar 通信。

---

## 项目结构

```
HanCast/
├── src/                        # Vue 3 前端
│   ├── components/             # UI 组件
│   │   ├── TitleBar.vue        # 自定义标题栏
│   │   ├── MediaInput.vue      # 媒体输入（拖拽/链接/粘贴）
│   │   ├── DeviceList.vue      # 设备列表
│   │   ├── DeviceCard.vue      # 设备卡片（投屏/重命名/移除）
│   │   └── CastController.vue  # 投屏控制栏
│   ├── stores/                 # Pinia 状态管理
│   ├── locales/                # 国际化资源
│   └── api/commands.ts         # Tauri invoke 封装
│
├── src-tauri/                  # Rust Tauri 壳层
│   ├── src/
│   │   ├── lib.rs              # 20 个 Tauri 命令定义
│   │   └── sidecar.rs          # SidecarManager（Rust ↔ Python）
│   └── Cargo.toml
│
├── hancast-backend/            # Python 后端
│   └── hancast_sidecar/
│       ├── main.py             # Sidecar 入口（stdin/stdout JSON 循环）
│       ├── commands.py         # 命令路由（20 个命令）
│       ├── ssdp.py             # SSDP 设备发现
│       ├── protocol/
│       │   ├── dlna.py         # DLNA 协议实现
│       │   └── server.py       # DLNA HTTP 服务
│       ├── renderer/
│       │   └── mpv.py          # MPV 渲染器（IPC 控制）
│       ├── media/
│       │   ├── parser.py       # 媒体文件/URL 解析
│       │   ├── bili_resolver.py # B站视频解析
│       │   └── server.py       # 本地文件 HTTP 服务 + 代理
│       └── xml/                # UPnP 描述文件
│
└── docs/                       # 设计文档
```

---

## 开发文档

| 文档 | 说明 |
|------|------|
| [CLAUDE.md](CLAUDE.md) | 项目指南与开发约束 |
| [前端设计规格](docs/Macast-Frontend-Spec.md) | UI 组件、样式、路由设计 |
| [后端设计规格](docs/HanCast-Backend-Spec.md) | Rust/Python 架构、通信协议 |
| [前端 API 接口](docs/Macast-Frontend-API.md) | 20 个 invoke 命令速查 |

---

## 许可证

[GPL-3.0](LICENSE) © 2024-2026 [lanzeweie](https://github.com/lanzeweie)

基于 [xfangfang/Macast](https://github.com/xfangfang/Macast) 二次开发，继承原项目协议。

## 致谢

- [xfangfang/Macast](https://github.com/xfangfang/Macast) — 原始项目
- [Tauri](https://tauri.app/) — 跨平台桌面应用框架
- [akFace/mpv.config](https://github.com/akFace/mpv.config) — MPV 主题皮肤（modernz）
