# VeriPower 架构

[English](ARCHITECTURE.md)

## 总体设计

VeriPower 是一套面向 coding agent 的芯片前端开发方法，以插件形式接入通用 agent harness。
开发采用螺旋式工程方法：设计与检验以共同的功能要求和功耗、性能、面积（PPA）目标为依据，
通过反馈和关联修订协同演进。交付既要求成果满足需求且相互配套，也要求规定的工程活动实际完成。

**领域 skills** 提供专业指导，配套脚本负责运行工具和检查结果。**流程引擎**依据声明的依赖、
工程成果和运行记录，确定需要开展哪些工作、何时可以开展。**编排 agent** 向引擎查询下一步行动，
通过 harness 安排执行并收取结果。

Harness 提供模型交互、上下文、工具和子 agent，并管理文件访问与工具执行权限。
适配器将共享 skills 和编排接入各 harness 的原生能力。EDA 工具作为外部程序运行，产生报告和成果。
工程师明确需求，并授权 agent 作出相应的工程决定。

<!-- Reused unchanged from the VeriPower paper. -->
<p align="center">
  <a href="../assets/veripower-methodology-and-mechanisms.png">
    <img src="https://raw.githubusercontent.com/chipweaver/veripower/956740970578be25fc61fe5d8e5b310433af6e7b/assets/veripower-methodology-and-mechanisms.png" alt="设计与检验围绕共同需求演进；编排 agent 衔接任务执行与流程协调" width="960" />
  </a>
  <br>
  <sub>开发方法与执行机制 · <a href="../assets/veripower-methodology-and-mechanisms.png">查看原图</a></sub>
</p>

专业工作包含三个相互关联的方面：

- **设计论证。** 规格与 RTL 设计结合自顶向下的需求细化与自底向上的可行性分析。
  规格明确边界和约束，RTL 设计确定内部模块划分。
- **需求驱动的检验。** 功能验证规划依据需求和独立参考材料建立预期行为；独立评审核查激励、
  观测与检查逻辑能否发现需求违例。分析任务负责规划和评价自身的测量工作，例如功耗分析依据原始需求、
  规格和适用的验证材料设计实验。
- **修订分析。** 执行者诊断偏差成因，评估拟议修改对其他要求和成果的影响。

规格任务将原始要求整理为需求台账，为每项要求赋予稳定标识，供设计决定、测试点、测量和判定引用。
形成或修订台账与规格时，均需对照原始材料核查，使各任务始终围绕同一需求开展工作。

## 工程与任务组合

**Workspace** 是工程目录，保存原始需求材料、已发布成果、选定目标，以及运行和决策记录。
**任务（task）**是工程责任单元，有明确的输入、工作目标、交付成果和评估责任。
**Skill** 提供完成这项工作的专业指导。
每次派发任务都会建立一次**运行（run）**，即一次执行，在工程内分配独立工作目录，
并带入相关已有成果，供执行者接续工作。

一份声明以 `workspace` 指定工程，以 `targets` 表达本次交付需要取得的任务结论，而非执行序列。
通过 `apply` 提交后，目标随工程保存；引擎依据目标和工程现状选择后续工作。
重复提交相同目标会保留既有选择和工程历史。后续交付可从完整注册表中选择其他任务。

引擎使用三类关系：

| 关系 | 作用 |
|---|---|
| 成果依赖 | 确定输入来源、检查输入可用性，并界定上游修订责任 |
| 工程前置 | 规定开工前必须满足哪些检查结论 |
| 条件顺序 | 相关任务都有工作时安排先后 |

下图展示任务间的成果依赖、工程前置和条件顺序：

<p align="center">
  <img src="https://raw.githubusercontent.com/chipweaver/veripower/956740970578be25fc61fe5d8e5b310433af6e7b/assets/veripower-task-relations.png" alt="任务间的成果依赖、工程前置和条件顺序" width="640" />
  <br>
  <sub>任务关系 · 细实线：成果依赖；粗实线：工程前置；虚线：条件顺序。</sub>
</p>

[查看原图](https://github.com/chipweaver/veripower/blob/956740970578be25fc61fe5d8e5b310433af6e7b/assets/veripower-task-relations.png)

引擎沿成果依赖和工程前置补齐目标所需工作，合并共同部分；条件顺序仅安排相关工作的先后。

实际调度还结合本轮已开展的工作、未解决的失败和已发布成果的变化。
形成结论的任务须等到输入可用，且生产任务和工程前置有有效结论后才会派发；已有有效结论可复用。

## 执行与协同修订

### 执行与证据

编排者向引擎查询下一步行动。引擎派发时提供输入位置、已有成果和返工依据；编排者按照任务声明，
以 `execution: main-thread` 安排在主对话执行，以 `execution: subagent` 安排后台执行者。
执行者在指定工作目录内完成该任务的工作与检查，后台提示使用
[task-subagent.md.tpl](../framework/references/prompts/task-subagent.md.tpl)。

任务脚本检查成果结构、工具执行情况和所支持的数值目标。执行者则结合本任务负责的需求，
评估方法、分析范围及测量结果是否足以支持结论，再通过任务 CLI 提交判定与证据，由 CLI 写入统一结果格式。

编排者通过 harness 确认执行者结束后，调用引擎收取结果并发布声明的输出。
对于形成任务结论的运行，引擎在派发时记录输入版本，在收取时记录输出版本，使评估与实际使用、
交付的成果对应起来：

<!-- Reused unchanged from the VeriPower paper. -->
<p align="center">
  <a href="../assets/veripower-task-artifact-relations.png">
    <img src="https://raw.githubusercontent.com/chipweaver/veripower/956740970578be25fc61fe5d8e5b310433af6e7b/assets/veripower-task-artifact-relations.png" alt="任务使用输入、产生输出并报告判定与证据；结论关联记录的输入和输出版本" width="800" />
  </a>
  <br>
  <sub>任务、成果与结论 · <a href="../assets/veripower-task-artifact-relations.png">查看原图</a></sub>
</p>

对于形成完成结论的任务，只有最新收取的结果判定通过，且记录中的输入、输出仍可读取、内容指纹仍一致，其通过结论才可复用。

### 诊断与修订

以仿真在合法输入上发现输出误差为例。执行者比较实现、独立预期与测试设置，判断偏差成因。
若问题出在 RTL，由 RTL 设计任务负责修复。精度或控制逻辑的调整也可能影响延迟、复位行为及相关测试。

修订由失败任务自身或其成果依赖链中的上游任务承担。引擎将分配给同一任务的问题合并到一次返工。
即使已有结论仍然有效，负责的任务也要回应新的修订指派。
受阻运行未形成新的工程评估，尚未解决的失败和修订责任继续保留。

仿真失败而修订归属不清时，由 `simulation-triage` 任务调查该次失败运行。
它报告诊断与修订归属，不形成完成结论。未解决的归因交回编排者，
在任务授权内继续调查或作出决定。

引擎依据成果依赖和实际版本变化识别需要重新评估的结论，执行者确定哪些证据仍适用、
哪些检查需要重做。独立工作可并行；依赖修订成果的工作须等待所需成果可用，且生产任务结论有效。

## 接续工作与交付验收

会话中断后，可依据已保存的目标和运行记录接续工作；编排者结合 harness 状态，处理尚未收取的运行。
本轮交付完成后，可在同一 workspace 选择下一组目标，复用工程材料和仍然适用的结论。
更换目标前需完成全部已派发运行的结果收取。目标变更后，尚未解决的失败和成果修改引起的再评估责任仍需处理。

所有必需任务的通过结论均适用于当前成果，且全部已派发运行均已收取时，引擎返回 `DONE`。
编排者对照原始需求汇总证据，说明交付结论及其适用范围。

如果任务要求记录验收决定，编排者核查必要结论与已发布成果，再通过 `signoff` 记录授权范围内的决定。
这份记录对应当时的证据和交付范围；工程后续发生变化时，引擎会重新检查这些依据是否仍然适用。

## 实现入口

注册表包含九项任务，其中八项形成完成结论，`simulation-triage` 报告诊断。
结果以 `task` 标识任务，以 `task_specific` 保存专有数据。状态视图通过 `status.tasks`
列出八项形成完成结论的任务。

| 职责 | 入口 |
|---|---|
| 工程方法、评审与工具指导 | [Skills](../skills/)，及其参考材料和脚本 |
| 任务结果接口 | [公共结果 schema](../framework/references/schemas/envelope.schema.json) |
| Agent 编排 | [design-flow](../skills/design-flow/SKILL.md) |
| 任务声明与成果依赖 | [rules.py](../framework/scripts/rules.py) |
| 任务选择与组合 | [workflow.py](../framework/scripts/workflow.py) |
| 结果有效性、调度与发布 | [kernel.py](../framework/scripts/kernel.py) 和 [framework 组件](../framework/README.md) |
| Agent harness 适配 | [Claude Code](../.claude/README.md)、[OpenCode](https://github.com/chipweaver/veripower/blob/956740970578be25fc61fe5d8e5b310433af6e7b/.opencode/README.md)、[DeepSeek Harness](https://github.com/chipweaver/veripower/blob/956740970578be25fc61fe5d8e5b310433af6e7b/.dsh/README.md)、[Codex](../.codex-plugin/README.md) |

工程准备、命令使用和交付复核见[用户指南](USER-MANUAL.zh.md)，开发与验证约定见
[Contributing](https://github.com/chipweaver/veripower/blob/956740970578be25fc61fe5d8e5b310433af6e7b/CONTRIBUTING.md)。
