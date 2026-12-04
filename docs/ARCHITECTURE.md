# VeriPower Architecture

[中文版](ARCHITECTURE.zh.md)

## Overall design

VeriPower is a chip front-end development method for coding agents, implemented
as a plugin for general-purpose agent harnesses. It takes a spiral approach:
design and checking evolve together through feedback and coordinated revisions
under shared functional requirements and power, performance and area (PPA)
targets. Delivery requires consistent artifacts that meet those requirements
and completion of the prescribed engineering activities.

**Domain-specific skills** provide engineering guidance, backed by scripts that
run tools and check their outputs. **The workflow engine** uses declared
dependencies, artifacts and run history to determine what work is needed and
when it can run. An **orchestrating agent** requests the next action from the
engine, arranges execution through the harness and collects results.

The harness provides model interaction, context, tools and subagents, and
enforces file and tool access permissions. Adapters connect the shared skills
and orchestration to each host's native execution facilities. EDA programs
produce the reports and artifacts used by tasks. Engineers set the requirements
and delegate engineering decisions.

<!-- Reused unchanged from the VeriPower paper. -->
<p align="center">
  <a href="../assets/veripower-methodology-and-mechanisms.png">
    <img src="https://raw.githubusercontent.com/chipweaver/veripower/2557804940e659f7313c7553dd63fcd7798d1fd7/assets/veripower-methodology-and-mechanisms.png" alt="Design and checking evolve under shared requirements; an orchestrating agent connects task execution with workflow coordination" width="960" />
  </a>
  <br>
  <sub>Development method and execution mechanisms · <a href="../assets/veripower-methodology-and-mechanisms.png">View full size</a></sub>
</p>

Professional work combines three activities:

- **Design reasoning.** Specification and RTL design combine top-down requirement
  refinement with bottom-up feasibility analysis. The specification establishes
  boundaries and constraints; RTL design determines the internal module decomposition.
- **Requirements-driven checking.** Functional verification planning derives
  expected behavior from requirements and independent references. Independent
  reviews assess whether stimuli, observations and checking logic can expose
  violations. Analysis tasks plan and assess their own measurements: power
  analysis, for example, develops experiments from the original requirements,
  specification and reusable verification material.
- **Revision analysis.** Executors diagnose discrepancies and assess the effects
  of proposed changes on other requirements and artifacts.

The specification organizes the original requirements into a ledger with stable
identifiers. Design decisions, testpoints, measurements and verdicts refer to
those requirements. The ledger and specification are checked against the source
materials when created or revised, keeping work across tasks grounded in the
same requirements.

## Engineering workspace and task composition

A **workspace** holds the project's original requirements, published artifacts,
selected goals, run history and decision records. A **task** is a unit of
engineering responsibility with defined inputs, objectives, deliverables and
assessment. A **skill** provides the professional guidance for that work.
Dispatching a task creates a **run**, one execution with a separate working
directory inside the workspace. Relevant existing products are carried into that
directory so work can continue from them.

A declaration identifies the `workspace` and lists the required task
conclusions in `targets`, not an execution sequence. The `apply` command records
those goals; scheduling uses them and the current engineering state to select work.
Applying the same targets again preserves the existing selection and history.
Later deliveries can select other tasks from the full registry.

The engine uses three kinds of relationship:

| Relationship | Role |
|---|---|
| Artifact inputs | Identify producers, check input availability and determine upstream repair responsibility |
| Engineering prerequisites | Include checks whose conclusions must be valid before work starts |
| Conditional ordering | Sequence related tasks when both need work |

The graph shows artifact inputs, engineering prerequisites and conditional
ordering between tasks:

<p align="center">
  <img src="https://raw.githubusercontent.com/chipweaver/veripower/2557804940e659f7313c7553dd63fcd7798d1fd7/assets/veripower-task-relations.png" alt="Artifact dependencies, engineering prerequisites and conditional ordering between tasks" width="640" />
  <br>
  <sub>Task relationships · Thin solid arrows: artifact inputs; thick solid arrows: engineering prerequisites; dashed arrows: conditional ordering.</sub>
</p>

[View full size](https://github.com/chipweaver/veripower/blob/2557804940e659f7313c7553dd63fcd7798d1fd7/assets/veripower-task-relations.png)

The engine follows artifact inputs and engineering prerequisites to include the
required work for the selected goals, merging shared tasks. Conditional ordering
only sequences the relevant work.

Scheduling also accounts for work already undertaken in the current delivery,
unresolved failures and published artifact changes. Conclusion-producing tasks
wait for available inputs and valid producer and prerequisite conclusions before
dispatch; existing valid conclusions can be reused.

## Execution and coordinated revision

### Execution and evidence

The orchestrator asks the engine for the next action. A dispatch provides input
locations, existing artifacts and rework context. According to the task
declaration, `execution: main-thread` uses the main conversation and
`execution: subagent` uses a background executor. Executors develop and check their
products within the assigned workdir. Background prompts use
[task-subagent.md.tpl](../framework/references/prompts/task-subagent.md.tpl).

Task scripts check artifact structure, tool execution and supported numerical
targets. Executors judge whether the methods, analysis scope and measurements
provide adequate evidence for the requirements assigned to the task. Each
executor records its verdict and supporting evidence through the task CLI,
which writes the common result format.

After confirming executor completion through the harness, the orchestrator asks
the engine to collect the result and publish the declared outputs. For runs that
establish task conclusions, the engine records input versions at dispatch and
output versions at collection. These records tie the assessment to the artifacts
used and delivered:

<!-- Reused unchanged from the VeriPower paper. -->
<p align="center">
  <a href="../assets/veripower-task-artifact-relations.png">
    <img src="https://raw.githubusercontent.com/chipweaver/veripower/2557804940e659f7313c7553dd63fcd7798d1fd7/assets/veripower-task-artifact-relations.png" alt="A task uses inputs, produces outputs and reports a verdict and evidence; the conclusion is associated with recorded input and output versions" width="800" />
  </a>
  <br>
  <sub>Tasks, artifacts and conclusions · <a href="../assets/veripower-task-artifact-relations.png">View full size</a></sub>
</p>

A conclusion-producing task has a reusable passing conclusion when its latest collected result
passes and the recorded inputs and outputs remain readable and match their
fingerprints.

### Diagnosis and repair

Consider a simulation that finds an output error on a valid input. The executor
compares the implementation, independent expectation and test setup to identify
the cause. If RTL is at fault, RTL design owns the repair. Changes to precision
or control can also affect latency, reset behavior and related tests.

The failed task or a task in its upstream artifact dependency chain may own a
repair. The engine groups issues assigned to the same task into one rework run.
A task must respond to a new repair assignment even if its earlier pass remains
applicable. Blocked attempts do not clear outstanding failures or repair
assignments, because they produce no new engineering assessment.

When ownership of a simulation failure is unclear, the `simulation-triage` task
investigates the failed run. It reports diagnosis and repair ownership, not a
completion conclusion. Unresolved attribution returns to the orchestrator
for investigation or a decision within the task's authorization.

The engine uses artifact dependencies and changed versions to identify
conclusions needing reassessment. Executors determine which evidence remains
applicable and which checks need to be repeated. Independent work can run
concurrently; work depending on a revision waits for the required artifacts and
valid producer conclusions.

## Continuity, completion and acceptance

Work resumes across sessions from the saved goals and run history, with harness
status providing the information needed to handle uncollected runs. Later
deliveries can select new targets in the same workspace and reuse applicable
artifacts and conclusions. All dispatched runs must be collected before a
different selection is adopted. Outstanding failures and change-driven
reassessment duties carry over when targets change.

The engine returns `DONE` when every required task has a passing conclusion
applicable to the current artifacts and all dispatched runs have been collected.
The orchestrator consolidates the evidence against the original requirements and
reports what the delivery establishes and its limits.

If the task calls for recorded acceptance, the orchestrator checks the required
conclusions and published deliverables, then records the authorized decision
through `signoff`. Sign-off applies to the recorded evidence and delivery scope.
As the project changes, the engine checks whether that basis still holds.

## Implementation entry points

The registry contains nine tasks. Eight establish completion conclusions;
`simulation-triage` reports diagnosis. Results identify the task in `task` and carry
task-specific data in `task_specific`. The status view lists the eight
conclusion-producing tasks in `status.tasks`.

| Responsibility | Entry point |
|---|---|
| Engineering methods, reviews and tool guidance | [Skills](../skills/), with their references and scripts |
| Task result interface | [Shared result schema](../framework/references/schemas/envelope.schema.json) |
| Agent orchestration | [design-flow](../skills/design-flow/SKILL.md) |
| Task declarations and artifact dependencies | [rules.py](../framework/scripts/rules.py) |
| Task selection and composition | [workflow.py](../framework/scripts/workflow.py) |
| Result validity, scheduling and publication | [kernel.py](../framework/scripts/kernel.py) and the [framework components](../framework/README.md) |
| Agent harness integration | [Claude Code](../.claude/README.md), [OpenCode](https://github.com/chipweaver/veripower/blob/2557804940e659f7313c7553dd63fcd7798d1fd7/.opencode/README.md), [DeepSeek Harness](https://github.com/chipweaver/veripower/blob/2557804940e659f7313c7553dd63fcd7798d1fd7/.dsh/README.md), [Codex](../.codex-plugin/README.md) |

Workspace setup, commands and delivery review are covered in the
[user guide](USER-MANUAL.md). Development and validation practices are in
[Contributing](https://github.com/chipweaver/veripower/blob/2557804940e659f7313c7553dd63fcd7798d1fd7/CONTRIBUTING.md).
