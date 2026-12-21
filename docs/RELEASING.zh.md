# 发布 VeriPower

[English](RELEASING.md)

## 日常发布

按[版本规范](../CONTRIBUTING.md#versioning)更新版本号，提交改动并完成审阅。
在 GitHub Actions 中打开 [Release 工作流](../.github/workflows/release.yml)，
选择 **Run workflow**，指定已审阅的源码分支或标签。也可以用 GitHub CLI 触发发布。

```bash
gh workflow run release.yml --ref <source-branch-or-tag>
```

工作流使用触发时分支或标签所指向的提交。若要锁定已经审阅的版本，建议使用不可变的源码标签。
普通推送不会触发发布。

两个分发包使用同一份源码和同一个版本号。构建和验证通过后，工作流按下表顺序发布。

| 发布位置 | 发布内容 |
|---|---|
| npm | `@chipweaver/veripower` 适用于 DeepSeek Harness CLI（含 `dsh web`，不含 DSH Desktop）及 OpenCode v2。`latest` 指向本次版本。 |
| Git | `release` 分支提供 Claude Code 和 Codex 插件及各自的 marketplace。`plugin-vX.Y.Z` 标记插件提交，`vX.Y.Z` 标记源码提交。 |
| GitHub Release | 保存两个归档和 `manifest.json`，可据此核对源码提交、版本、文件哈希、可执行权限和 npm 完整性校验值。 |

最后，工作流会通过四个 agent harness 的公开入口安装插件，核对版本、安装路径和文件，
并验证更新、禁用、重新启用、移除和重装。所有检查通过后，发布才算完成。

## 发布中断后重试

排除故障后，在 GitHub Actions 中打开失败的运行记录，选择 **Re-run all jobs**，
沿用原来的源码提交。本地重试时，使用原提交和已验证的构建产物。

如果 npm 已发布新版本，但 Git 或 GitHub Release 尚未更新，可以直接重试。
脚本会复用内容一致的版本和附件，核对下载的 npm 包和 `latest` 指向的版本，
再一并更新 `release` 分支和插件标签。若远端查询失败或内容不一致，脚本会停止发布。
请核对远端状态，保持已发布的版本标签不变。

## 在本地构建和验证

切换到待验证的源码提交，在仓库根目录执行以下命令。请为本次构建指定一个尚不存在的输出目录。

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
npm ci --ignore-scripts
python scripts/build.py build --ref HEAD --output /tmp/veripower-distributions
python scripts/build.py verify /tmp/veripower-distributions
```

[分发清单](../scripts/files.json)列出两个渠道共用的文件和各自的适配器。
构建脚本从指定提交读取文件，生成 `git/`、`npm/`、两个归档和 `manifest.json`。
`verify` 对照 `manifest.json` 核验归档和输出目录。

按[开发指南](../CONTRIBUTING.md#development-and-validation)检查源码。
验证分发包时，先将环境变量 `VERIPOWER_RELEASE_OUTPUT` 设为本次构建的输出目录，
再按[测试说明](../tests/README.md#distribution-and-installation-checks)执行检查。
若本地工具版本与[发布工作流](../.github/workflows/release.yml)不同，请记录实际版本。

- 核对版本号、源码提交、运行文件、可执行权限和适配器。用户指南应直接链接到包内的安装指南，
  其他平台的安装指南和架构文档则链接到 GitHub 上对应的源码提交。
- 在源码目录之外运行解包后的框架 CLI。检查各平台加载的技能、主会话与子任务的上下文、
  完成通知，以及工具调用获准和被拒绝时的行为。
- 在隔离环境中测试安装和版本升级。更新或移除插件前，等正在执行的任务结束并收取结果。
  用新会话检查插件状态、钩子信任设置和命令权限。

## 首次发布 npm 包

首次发布时，请使用在 npm 的 `chipweaver` 组织中有发布权限的账户。验证邮箱并启用双重认证后，
在本地执行 `npm login`。确认你可以用 Git 推送分支和标签，并用 GitHub CLI 创建 GitHub Release。

完成本地验证后，确认 `HEAD` 与 `manifest.json` 中的源码提交一致。
发布脚本使用输出目录中的 npm 归档。若需要在浏览器中授权，打开终端打印的网址即可。

```bash
npm_config_browser=false python scripts/publish.py /tmp/veripower-distributions
```

本地发布后，手动执行与工作流相同的公开安装检查。

```bash
VERIPOWER_RELEASE_OUTPUT=/tmp/veripower-distributions \
VERIPOWER_INSTALL_TESTS=1 VERIPOWER_PUBLIC_INSTALL=1 \
python -m pytest -q tests/unit/test_release.py -k native_installation_lifecycle
```

### 为后续发布配置 Trusted Publisher

npm 要求新配置在两天内成功发布一次，建议等下一个版本准备就绪后再配置。
在 npm 包设置中选择 GitHub Actions，按 [npm 的配置说明](https://docs.npmjs.com/trusted-publishers/)填写以下信息。

| 设置 | 值 |
|---|---|
| GitHub 组织和仓库 | `chipweaver` / `veripower` |
| 工作流文件名 | `release.yml` |
| 允许的操作 | 允许直接执行 `npm publish` |

默认分支上需有该工作流，才能手动触发。工作流使用 GitHub 托管的 runner 和
`id-token: write` 权限，通过 OIDC 向 npm 认证，无需保存长期发布令牌。
npm 会为从公开仓库发布的公开包自动生成来源证明。

请用新版本验证 OIDC 认证。重试已发布的版本时，脚本会跳过 `npm publish`。
