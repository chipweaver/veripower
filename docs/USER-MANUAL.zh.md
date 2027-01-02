# VeriPower 用户指南

[English](USER-MANUAL.md)

本指南面向使用 coding agent 开展芯片前端开发的工程师，介绍如何准备任务、运行流程、复核成果，以及在修改或中断后继续工作。下文提示语中的 `{workspace_dir}` 请替换为工程工作目录的绝对路径；该目录保存原始需求、生成的成果和运行历史。

## 1. 准备环境

按所用 agent harness 的安装指南启用 VeriPower。

[Claude Code][claude] · [OpenCode][opencode] · [DeepSeek Harness][dsh] · [Codex][codex]

开启新会话，让 agent 列出可用的 VeriPower skills，确认插件已加载。

流程脚本需要 Python 3.10 或更高版本，以及 [requirements.txt](../requirements.txt) 中列出的依赖。将依赖安装到 agent 使用的 Python 环境中。在源码仓库目录下可执行：

```bash
python3 -m pip install -r requirements.txt
```

随插件提供的任务使用 Synopsys SpyGlass、VCS/UVM、Verdi 波形工具、Design Compiler，以及用于时序和功耗分析的 PrimeTime。按本次交付及其必要前置准备工具、许可证和单元库，并在启动 agent harness 的环境中提供相关配置。具体设置与工具排障见 [EDA 环境说明](eda-env.zh.md)。

可在独立会话中检查环境是否就绪：

> 使用 env-precheck skill，检查功能验证、综合及其必要前置所需的环境。

该检查确认工具是否可用，并通过小型任务检查许可证与实际执行情况，报告哪些任务可以运行、哪些问题需要处理。运行相关任务前，先解决报告中的环境问题。配置工具期间可以先准备需求。

### 导入记忆（可选）

使用 `memory-import` 时，告诉 agent 你希望它记住哪些内容。你可以指定已有资料中的整份文档或部分段落，也可以选择采用 [VeriPower 团队推荐的工程实践](recommended-practices.md)。

导入后，workspace 中的 agent 可以按任务需要查阅和使用这些记忆。当前 agent harness 负责管理记忆并决定其作用范围。

## 2. 明确任务

### 准备需求与参考材料

选定工程目录后，将原始需求和参考材料放在 `intent/` 下。你可以自行准备这些文件，也可以请 agent 帮忙整理。

```text
workspace_dir/
├── AGENTS.md            工程指令（可选）
├── CODING_RULES.md      编码规范（可选）
└── intent/
    ├── brainstorm.md    原始需求
    └── ...              参考模型、寄存器表等
```

将原始需求写入 `intent/brainstorm.md`。已有规格文档可以沿用原来的格式。请写明以下内容。

- 要求的行为、接口、时钟与复位。
- 时序、面积、功耗和覆盖率目标，以及单位和适用条件。
- 各项参考材料的用途，包括已有 RTL 或测试。
- 尚未确定的设计选择、委托 agent 作出的决定，以及明确不设限制的指标。

在需求中引用参考文件时，请将文件本身复制到 `intent/`。流程会跟踪符号链接的目标路径及其指向的内容，但只备份链接不会保存外部文件。

如果需求尚未明确，可以在独立会话中请 agent 协助梳理。

> 为 {workspace_dir} 运行 brainstorm skill，依据提供的需求和参考材料明确设计任务。

启动流程前，复核 `intent/brainstorm.md` 及其引用材料。已有 RTL 和测试可供参考，相关任务仍需通过流程确认完成。

### 配置工程编码规范（可选）

要让 agent 在编写和审查 RTL 及验证代码时遵循团队规范，可在工程根目录的指令文件（如 `AGENTS.md` 或 `CLAUDE.md`）中加入以下约定。

```markdown
Read and follow the applicable sections of the [project coding rules](CODING_RULES.md) when writing or reviewing code.
```

如果团队已有规范，将链接中的 `CODING_RULES.md` 换成实际路径即可。若采用 [lowRISC Verilog Coding Style Guide](https://github.com/lowRISC/style-guides/blob/9c15ff5dce23eef969e00ab3715153967419eadd/VerilogCodingStyle.md)，可直接在工程根目录运行以下命令。

```bash
curl -fsSL https://raw.githubusercontent.com/lowRISC/style-guides/9c15ff5dce23eef969e00ab3715153967419eadd/VerilogCodingStyle.md \
  -o CODING_RULES.md
```

### 确定交付目标

可以直接告诉 agent 本次需要交付什么，也可以用声明文件指定目标。例如，下面的声明要求完成功能验证和综合。

```yaml
workspace: ./projects/fifo
targets:
  - simulation
  - synthesis
```

`workspace` 指定新建或已有的工程目录。相对路径以声明文件所在目录为基准。迁移工程时，请移动整个工程目录。如果原路径仍指向迁移后的目录，就无需修改 `workspace`。

`targets` 指定本次交付需要取得的任务结论。可选目标及其成果见[任务与成果表](#4-复核与保存成果)。引擎按依赖关系安排执行顺序，复用仍然有效的成果，补齐必要的前置任务和检查。例如，综合需要先完成规格和 RTL 设计，并通过 lint/CDC 检查。

声明文件可以自行命名，也可以交给 agent 创建。Agent 提交声明后，目标会保存在工程中。修改声明后，需重新提交才能生效。待本次交付完成后，再[指定下一组目标](#5-继续与修订工程)。

请说明哪些工程决策需要你确认，以及是否需要记录验收决定。Agent 在授权范围内开展工作，需要你补充信息或作出决定时会主动询问。工具执行权限由 agent harness 控制。

## 3. 启动并跟进工作

从工程根目录启动 agent harness，以便加载工程指令。确认 VeriPower 已启用后，在新会话中提出本次目标。

> 为 {workspace_dir} 运行 design-flow skill，使用我提供的原始需求和参考材料，本次完成功能验证和综合。

如果已经准备好声明，附上文件路径，让 agent 使用它。

查看进度时，可以问：

> 报告 {workspace_dir} 的当前状态，包括未完成的工作、失败的检查，以及需要我决定的事项。

判断进度需要结合本次目标和实际需要完成的工作。后者包括必要前置，也可能包括修复缺陷、重新评估修改影响等工作。状态视图列出八项形成完成结论的任务；`simulation-triage` 的诊断记录在运行历史中。必要范围之外的任务显示为 `missing`，不影响本次交付完成。

各任务的状态含义如下：

| 状态 | 含义与后续处理 |
|---|---|
| `missing` | 尚未收取过结果；本次需要该任务时，由 agent 安排工作。 |
| `in-flight` | 工作已派发，结果尚未收取。 |
| `valid` | 最新结果通过，且当前文件仍与记录一致。 |
| `stale` | 通过后，记录的输入或输出发生变化，需要重新评估受影响的工作。 |
| `failed` | 最新任务判定失败，由 agent 调查原因并安排修复。 |
| `blocked` | 收取时未能取得可用的任务结果，需要处理报告的原因。 |

工作停住时，让 agent 说明涉及的任务、相关证据和下一步建议。缺少工具或许可证时，参照环境说明并使用 `env-precheck` 检查。设计或验证发现问题时，按需补充需求说明，由 agent 调查并修复。

## 4. 复核与保存成果

工作进行期间即可查看已发布的结果。可以要求 agent 对照原始需求汇总交付情况：

> 对照原始需求汇总 {workspace_dir} 的成果，列出每项需求的判定与技术证据，并说明测量条件、未解决的问题，以及需要在流程外另行判定的需求。

按本次涉及的任务查看下表中的成果。任务名称也可用于声明中的 `targets`。目录相对于 `{workspace_dir}`，文件名相对于所在行的目录。各任务的 `result.json` 记录判定和实际发布的成果清单。

| 任务与复核内容 | 目录 | 优先查看 |
|---|---|---|
| `specification`：方案说明与需求台账 | `Design/specification/` | `design.md`、`requirements.json` |
| `simulation-plan`：验证规划 | `Verification/simulation-plan/` | `plan/verification-plan.md` 及 `plan/` 下的配套材料 |
| `rtl-design`：RTL 实现 | `Design/rtl-design/` | `src/`、`rtl-files.json` |
| `simulation`：功能仿真 | `Verification/simulation/` | `case-results-summary.md`、`structural-coverage.json`、`check-review.md`、`logs/` |
| `lint-cdc`：Lint / CDC | `Design/lint-cdc/` | `lint-report.txt`、`cdc-report.txt` |
| `synthesis`：逻辑综合 | `Design/synthesis/` | `out/`、`reports/` |
| `timing-analysis`：时序分析 | `Design/timing-analysis/` | `timing-report.txt` |
| `power-analysis`：功耗分析 | `Verification/power-analysis/` | `analysis.md`、`reports_ptpx/` |

从需求台账中的需求标识出发，核对设计决定、测试点和任务判定是否对应原始要求，有无遗漏或放宽。再检查以下内容：

- 对照测试计划与实际执行结果，检查尚未验证的要求。预期行为应依据需求和独立参考材料建立。
- 核对单位、条件和分析范围。功耗结果是已执行场景在测量区间内的平均功耗。
- 查看豁免的技术依据、尚未解决的问题，以及由流程外部负责判定的需求。

### 完成与验收

所有必需任务都有适用于当前成果的通过结果，且全部已派发运行均已收取时，本次交付完成。让 agent 在摘要中说明哪些需求已有评估结论、哪些还需要后续工作。

任务要求记录验收决定时，让 agent 核查当前结论及其对应的交付成果，再按授权通过 `signoff` 记录决定。如果这一决定需要由你作出，agent 会提供技术依据并等待你确认。验收记录对应当时的证据；产生新的任务结论后，按任务要求重新验收。

### 保存工程

保留原始需求、设计与验证源码、约束，以及复核交付所需的证据。发布的 RTL、UVM 源码、约束、网表和报告，配齐所需文件、库和环境配置后，可以在 VeriPower 之外使用。交付中的符号链接及其目标必须由同一任务一并交付，不能只把目标留在运行目录中。

如需保留编译现场，请在重跑任务前单独归档。所有运行收取完毕、该任务新一轮通过且结论仍有效时，VeriPower 可能清理该任务以往交付中未发布、未被引用的构建产物：Lint/CDC 的 `spyglass_work/**/*.sdb`，仿真的 `simv`、`simv.daidir/` 和 `csrc/`，以及功耗分析的 `work/`。源码和证据请存放在这些路径之外。

需要保存可继续工作的工程时，先等待正在执行的工作结束，再为整个工程工作目录保存独立副本，包括 `events.jsonl`、已发布结果和 `runs/`，同时保存工具与库的配置。发布文件与运行文件可能通过硬链接共享内容，因此归档副本必须独立于工作中的原件。

本版将验证计划及其配套材料放在 `plan/` 下，并改变了目录和符号链接的指纹计算方式。请保留原版本用于复核旧工程；升级后，原有结论可能显示为已过期，原验收决定也可能不再适用。

## 5. 继续与修订工程

### 开展下一组交付

本次交付完成后，可以在同一工程中继续提出：

> 在同一工程中继续时序分析。

Agent 更新声明中的 `targets` 并重新提交，复用仍然适用的规格、RTL、lint/CDC 和综合结果。

### 修改设计或验证

说明修改目的以及必须保留的要求。例如：

> 分析并解决 {workspace_dir} 中这项时序问题，再执行受影响的检查，保持要求的功能和接口。

如果已经手工修改文件，请说明位置，将修改纳入版本管理，并让流程重新评估，同时说明哪些修改必须保留。Agent 会分析修改的实际影响，确定可复用的证据和需要重新开展的检验，再根据实现、分析条件和测量范围，选择重新运行工具或重新评价已有测量，形成新的任务结论。

### 修订需求

先让 agent 完成或停止正在执行的工作，并收取结果。流程将 `intent/` 保持为只读，因此需让 agent 恢复待修订文件和目录的写权限，再更新 `intent/brainstorm.md` 中的原始需求及受影响的参考材料。

需要讨论修订时，可以在独立会话中再次使用 `brainstorm`，以现有文档为输入。复核修订后的需求，再继续 `design-flow`，由 agent 根据更新后的材料重新评估本次所需工作。

### 中断后继续

保留工程工作目录，在启用 VeriPower 的新会话中提出：

> 按已保存的目标继续 {workspace_dir} 的设计流程，报告进度并完成剩余工作。

Agent 依据已保存的目标、工程历史和当前文件接续工作，核实并处理尚未结束或收取的工作，复用输入、输出仍与记录一致的通过结果。恢复会话时沿用已有目标。

上述操作背后的方法与协调机制见[架构文档][architecture]。

[claude]: ../.claude/README.md
[opencode]: ../.opencode/README.md
[dsh]: ../.dsh/README.md
[codex]: ../.codex-plugin/README.md
[architecture]: ARCHITECTURE.zh.md
