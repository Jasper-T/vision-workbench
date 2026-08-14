# 环境与发布

## 固定环境

| 工具 | 版本来源 | 安装/同步命令 |
| --- | --- | --- |
| Python | `.python-version` | `uv python install && uv sync --locked` |
| Python 依赖 | `pyproject.toml` + `uv.lock` | `uv sync --locked` |
| Node.js | `.node-version` | 使用 fnm、nvm 或 mise 安装该版本 |
| 前端依赖 | `frontend/package-lock.json` | `npm ci --prefix frontend` |
| Rust | `rust-toolchain.toml` | `rustup show` 会自动安装固定工具链 |
| Rust 依赖 | `frontend/src-tauri/Cargo.lock` | `cargo clippy --locked -- -D warnings` |

更新 Python 依赖后运行 `uv lock`；更新前端依赖时使用 `npm install --prefix frontend` 并提交新的 lockfile。`pyproject.toml` 显式固定官方 PyPI 与 PyTorch CUDA 索引，避免继承开发者机器的全局镜像。不要在 CI 中使用未锁定的安装命令。

运行时可配置项记录在 `.env.example`。开发版默认把状态写入 `.workbench/`，发布版使用操作系统的用户应用数据目录。

## 发布流程

发布工作流只响应 `vMAJOR.MINOR.PATCH` 格式的稳定版标签。

1. 将 `pyproject.toml`、`frontend/package.json`、`frontend/src-tauri/Cargo.toml` 和 `frontend/src-tauri/tauri.conf.json` 的版本改为同一值。
2. 把本次变更从 `CHANGELOG.md` 的 `[Unreleased]` 移到对应版本章节，并填写发布日期。
3. 本地执行发布前检查：

   ```bash
   VERSION=0.1.0
   uv lock --check
   uv sync --locked --extra test
   bash scripts/release.sh check "v$VERSION"
   uv run --no-sync ruff check backend tests
   uv run --no-sync pytest -q
   npm ci --prefix frontend
   npm run build --prefix frontend
   cargo clippy --locked --manifest-path frontend/src-tauri/Cargo.toml -- -D warnings
   ```

4. 提交变更，然后创建并推送带注释标签：

   ```bash
   VERSION=0.1.0
   git tag -a "v$VERSION" -m "Vision Workbench v$VERSION"
   git push origin main "v$VERSION"
   ```

GitHub Actions 会先验证版本和 CHANGELOG，再创建草稿 Release。Release 只包含 Linux、Windows、macOS 桌面安装包、`vision-workbench-web-vX.Y.Z.zip` 静态站点和 `SHA256SUMS.txt`；后端不生成发布附件，由使用者从对应 Tag 使用 Docker 自行部署。任一客户端产物失败时草稿会保留，便于修复后重新运行。

## 签名

- macOS 默认使用 ad-hoc 签名，用户仍可能需要在“隐私与安全性”中确认。正式发布可配置 `APPLE_CERTIFICATE`、`APPLE_CERTIFICATE_PASSWORD`、`APPLE_SIGNING_IDENTITY`、`APPLE_ID`、`APPLE_PASSWORD` 和 `APPLE_TEAM_ID`。
- Windows 当前生成未签名 NSIS 安装包。面向公众分发时建议配置代码签名证书。
- Linux 发布 Debian 包和 AppImage，不在工作流中生成 RPM。
