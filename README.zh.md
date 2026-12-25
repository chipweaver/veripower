<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-text-dark.png">
    <img alt="VeriPower" src="assets/logo-text-light.png" width="360">
  </picture>
</p>

<div align="center">
  <video src="https://github.com/user-attachments/assets/a6cdbca0-2702-46e0-ba16-d4a37e286236" controls></video>
</div>

[English](README.md) | 中文

论文：[VeriPower: A Spiral Approach to Agentic Chip Design and Verification](https://arxiv.org/abs/2612.01084)。

博客：[VeriPower：让 Coding agents 自主开发芯片](https://veripower.org/zh/blog/veripower/)。

**VeriPower** 是一套面向 coding agent 的芯片前端开发方法，以开源插件的形式提供。它组织 agent 从功能要求和功耗、性能、面积（PPA）目标出发，协同推进电路设计、验证与评估，在持续迭代与优化中形成满足要求的芯片实现。

VeriPower 以**螺旋式思想**组织芯片开发的持续迭代，使设计与检验围绕共同需求协同演进：

1. 通过编排 agent 与流程引擎协调芯片设计、验证和 PPA 评估等多项任务，实现独立任务的并行执行和整体开发的迭代闭环。
2. 在制定芯片规格、设计微架构、编写 RTL 代码时，自主开展候选方案的可行性分析和实验，避免只在“看似合理”的方案内反复优化。
3. 将原始芯片需求落实为贯穿各项任务的可执行检查，持续核查设计与修改是否满足要求，避免 agent 在长时间开发中偏离目标。

## 快速开始

### 1. 安装与环境

按所用 agent harness 的指南安装并启用 VeriPower（[Claude Code](.claude/README.md)、[OpenCode v2](.opencode/README.md)、[OpenCode v1.19.0](https://github.com/chipweaver/veripower/blob/opencode-v1/.opencode/README.md)、[DeepSeek Harness](.dsh/README.md) 或 [Codex](.codex-plugin/README.md)）。开启会话，让 agent 列出 VeriPower skills，确认插件已加载。

准备 agent 使用的执行环境：

- Python 3.10 或更高版本，以及 [requirements.txt](requirements.txt) 中列出的依赖。
- 完整流程需要 Synopsys SpyGlass、VCS/UVM、Verdi、Design Compiler 和 PrimeTime，以及相应许可证和单元库。具体配置见 [EDA 环境说明](docs/eda-env.zh.md)。

实际需要哪些工具，取决于本次交付目标及其前置。开展相关工作前，可以在独立会话中使用 `env-precheck`，检查工具和许可证是否可用。

### 2. 提供需求与参考材料

选定工程目录，以下用 `{workspace_dir}` 表示它的绝对路径。将原始需求和参考材料交给 agent 整理到 `{workspace_dir}/intent/`，也可以自行准备 `intent/brainstorm.md` 及其引用材料。

已有合适规格可直接使用；需要进一步梳理需求时，可在独立会话中使用 `brainstorm`，并在启动流程前复核生成的文档。

### 3. 启动流程

开启已启用 VeriPower 的新会话，指定工程目录和本次交付目标，例如：

> 为 `{workspace_dir}` 运行 `design-flow` skill，使用我提供的原始需求和参考材料，本次完成功能验证和综合。

Agent 可以根据你的任务创建配置声明，也可以使用你提供的声明。例如：

```yaml
# 工程工作目录，保存原始需求、生成成果和运行记录；也可接续已有工程。
workspace: /path/to/workspace

# 本次需要完成的交付目标；流程会补齐必要前置和检查，并安排执行顺序。
targets:
  - simulation
  - synthesis
```

交付成果随目标而定，包括规格、RTL、UVM 验证环境、约束、网表，以及验证和分析报告，发布到工程目录下的 `Design/` 和 `Verification/`。

同一工程可跨会话接续开发，本次交付完成后还可继续其他目标。配置和接续方式见[用户指南](docs/USER-MANUAL.zh.md)。

### 导入记忆（可选）

你可以通过 [`memory-import`](docs/USER-MANUAL.zh.md#导入记忆可选) 将已有资料中的内容导入为 agent 的记忆，供后续任务使用。VeriPower 团队也整理了一些[推荐工程实践](docs/recommended-practices.md)，可按需采用。

## 文档导航

- [使用 VeriPower 开展芯片开发](docs/USER-MANUAL.zh.md)
- [配置与排查 EDA 环境](docs/eda-env.zh.md)
- [理解 VeriPower 的方法与工作原理](docs/ARCHITECTURE.zh.md)
- [修改 VeriPower 与验证改动](CONTRIBUTING.md)
- [维护现有适配器或将 VeriPower 接入新的 agent harness](docs/ADAPTERS.md)

## 引用

```bibtex
@misc{ma2026veripower,
  title={VeriPower: A Spiral Approach to Agentic Chip Design and Verification},
  author={Haocheng Ma and Guanyuan Chen and Yier Jin},
  year={2026},
  eprint={2612.01084},
  archivePrefix={arXiv},
  primaryClass={cs.AR},
  url={https://arxiv.org/abs/2612.01084}
}
```

版本：v0.2.16 · [MIT 许可证](LICENSE) · [问题反馈](https://github.com/chipweaver/veripower/issues)
