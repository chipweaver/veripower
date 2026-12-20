# 发布 VeriPower

[English](RELEASING.md)

VeriPower 从同一源码提交和版本生成两类产物：

- Git `release` 分支包含 Claude Code、Codex 的完整插件及各自的原生 marketplace，
  用 `plugin-vX.Y.Z` 保留每次生成的文件树。
- 公开 npm 包 `@chipweaver/veripower` 包含 DSH CLI bundle（包括 `dsh web`）和
  OpenCode v2 适配器。本次范围不含 DSH Desktop。

源码标签为 `vX.Y.Z`。GitHub Release 保留两个归档和 `manifest.json`，记录源码提交、
版本、文件哈希、可执行权限及 npm integrity。插件提交仅保留生成文件树的历史，
与源码历史分开。

## 生成与验证

按[版本规范](../CONTRIBUTING.md#versioning)更新版本、提交发布输入，选定该提交：

```bash
python scripts/build.py build --ref <source-commit> --output /tmp/veripower-distributions
python scripts/build.py verify /tmp/veripower-distributions
```

使用尚不存在的输出目录。生成器通过临时 detached Git worktree 读取源码，创建
`git/`、`npm/`、两个归档和 `manifest.json`。[files.json](../scripts/files.json)
是唯一运行文件清单，包含完整技能与框架资源，再按渠道加入适配器。
源码 npm 包为 private；生成器创建可发布包及其明确的 `files` 列表，用户安装时无需构建。
Python 运行依赖放在 `requirements.txt`，仓库测试与 lint 依赖放在 `requirements-dev.txt`。

按 [CONTRIBUTING](../CONTRIBUTING.md#development-and-validation) 检查源码，
按[测试说明](../tests/README.md)检查生成产物，验收包括：

1. 运行文件与引用完整、适配器正确，版本、来源、可执行权限一致，无根目录开发材料。
2. 在 checkout 外运行解压后的框架 CLI；核对已安装技能集合、父子上下文、完成通知，
   以及原生权限允许/拒绝行为。
3. 隔离配置下的原生安装、实际版本升级、禁用、启用、移除和重装。
   更新、移除前收集活动执行器，之后检查新会话；安装不授予 hook 信任或命令权限。

验证基线为 Linux、Python 3.10+、Node.js 24.24.0、Claude Code 2.1.332、Codex CLI 0.173.0、
DSH CLI 0.3.0-rc.4 与 pnpm 11.21.0，以及 OpenCode 2.4.4。调整时记录实际测试版本。
测试配置与证据范围见[测试说明](../tests/README.md)。

## 首次发布与发布身份配置

新 npm 包需要先由已认证的维护者完成本机首次发布，随后才能配置 Trusted Publisher。
创建或加入 npm 的 `chipweaver` 组织，取得包发布权限。验证邮箱、启用 2FA，
并在发布机器上执行 `npm login`。

完成上述生成与验证后，将 checkout 切换到记录的源码提交，再对已验证输出执行：

```bash
npm_config_browser=false python scripts/publish.py /tmp/veripower-distributions
```

在浏览器中完成命令给出的认证链接。`browser=false` 输出链接，不在发布机器上启动浏览器。
发布器创建 npm 版本、Git 引用和 GitHub Release；npm 发布目标是生成产物。

包创建后，为它配置 npm Trusted Publisher：

| 字段 | 值 |
|---|---|
| GitHub owner / repository | `chipweaver` / `veripower` |
| Workflow filename | `release.yml` |
| Allowed action | 直接 `npm publish` |

使用 GitHub 托管 runner、`id-token: write`、Node.js 24 和 npm 11.5.1+。
OIDC 无需保存发布 token，公开仓库的公开包会自动生成来源证明。
账号配置见 [npm Trusted Publishing](https://docs.npmjs.com/trusted-publishers/)。
用后续新版本验证 OIDC；复用已发布版本会跳过 `npm publish`，不能证明 OIDC 已生效。

## 日常发布

[Release workflow](../.github/workflows/release.yml) 必须存在于仓库默认分支，
才能手动触发。配置 Trusted Publishing 后，在 Run workflow 中选择已审阅的源码分支
或不可变的源码标签，也可执行：

```bash
gh workflow run release.yml --ref <source-branch-or-tag>
```

Workflow 生成、验证并发布两类产物。GitHub 在触发时记录事件 SHA，检出、构建和
npm 来源证明使用同一提交。要发布某个确定的已审阅提交，选择指向它的不可变源码标签。
普通推送不会触发发布。

## 重跑未完成的发布

npm 接受发布后，发布器等待扫描完成、版本可用，再核对下载的 tarball 并推进 Git 引用；
Git 分支和插件标签一起更新。
Git 与 npm 分属两次事务，部分失败后用相同源码和产物重跑。已存在且一致的版本和
归档会被复用，内容冲突或查询失败则中止。版本引用保持不变，稳定发布指针向前推进。
重跑同一次 workflow run 会沿用原始事件 SHA。

## 复验公开安装

发布后，workflow 通过四个 agent harness 的公开入口重复原生安装检查。
本机首次发布后，执行：

```bash
VERIPOWER_RELEASE_OUTPUT=/tmp/veripower-distributions \
VERIPOWER_INSTALL_TESTS=1 VERIPOWER_PUBLIC_INSTALL=1 \
python -m pytest -q tests/unit/test_release.py -k native_installation_lifecycle
```

核对 npm `latest`、Git `release` 分支、实际安装版本与路径、技能、上下文和生命周期行为。
通过后才算发布完成。安装命令见各 harness 的安装指南。
