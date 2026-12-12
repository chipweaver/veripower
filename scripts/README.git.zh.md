# VeriPower

[English](README.md) | 中文

Give your coding agent a workflow for chip design and verification.

版本：v@VERSION@。

本产物包含完整的 Python 运行文件，以及以下两个 agent harness 的原生 Git 插件。

- [Claude Code 安装](.claude/README.md)
- [Codex 安装](.codex-plugin/README.md)

在 agent 使用的 Python 3.10+ 环境中安装 [requirements.txt](requirements.txt)
中的依赖，并按 [EDA 环境指南](docs/eda-env.zh.md)准备工具、库与许可证。

你可以通过 [`memory-import`](docs/USER-MANUAL.zh.md#导入记忆可选) 将已有资料中的内容导入为 agent 的记忆，供后续任务使用。VeriPower 团队也整理了一些[推荐工程实践](docs/recommended-practices.md)，可按需采用。

启动和恢复设计工程见[用户指南](docs/USER-MANUAL.zh.md)。
源码提交与版本记录在 [release.json](release.json) 中。

[源码与其他 agent harness](https://github.com/chipweaver/veripower) · [MIT 许可证](LICENSE)
