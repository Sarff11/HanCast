# AGENTS.md — HanCast 仓库协作约束

## 构建与发布红线（禁止本机 Windows 编译）

- **严禁本机编译或打包 Windows 桌面版**：
  - 禁止在本机运行 `打包资源/windows-build.ps1 -AllowLocalBuild`、`cargo tauri build`、`nuitka`、`ISCC.exe`、`hancast-backend/scripts/build_sidecar.py`。
  - 禁止为此在本机安装 Rust、Visual Studio Build Tools、Nuitka、Inno Setup 或打包用 Python 虚拟环境。
  - `打包资源/windows-build.ps1` 已默认启用 CI-only 拦截（仅当 `GITHUB_ACTIONS=true` 或 `CI=true` 时放行；AI 代理未经用户明确批准禁止传入 `-AllowLocalBuild`）。
- **统一走 GitHub Actions 云端构建**：
  - 工作流：`.github/workflows/windows-release.yml`。
  - 正式发版：推送 `v*` 标签，或在仓库 Actions 页面 / `gh workflow run windows-release.yml` 手动触发并设 `publish=true`。
  - 仅验证构建：手动触发时设 `publish=false`（仅产出 Actions Artifact，不创建 Release）。
- **本地允许的检查**：
  - 仅限轻量静态检查、前端类型检查或单元测试（前提是本机已安装对应轻量工具，不要为了检查而补装重型构建链）。
