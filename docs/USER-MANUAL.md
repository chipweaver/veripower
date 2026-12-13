# VeriPower User Guide

[中文版](USER-MANUAL.zh.md)

This guide is for engineers using a coding agent for chip front-end development.
It covers preparing a task, running the flow, reviewing results and continuing
after changes or interruptions. In the prompts below, replace `{workspace_dir}`
with the absolute path to your engineering workspace: the
directory containing its requirements, generated artifacts and run history.

## 1. Prepare the environment

Choose an agent harness, such as Claude Code, OpenCode, DeepSeek Harness or Codex,
and follow its installation guide:

[Claude Code](../.claude/README.md) · [OpenCode](https://github.com/chipweaver/veripower/blob/956740970578be25fc61fe5d8e5b310433af6e7b/.opencode/README.md) ·
[DeepSeek Harness](https://github.com/chipweaver/veripower/blob/956740970578be25fc61fe5d8e5b310433af6e7b/.dsh/README.md) · [Codex](../.codex-plugin/README.md)

These guides cover installation, enablement, updates and settings specific to each
harness. Start a session with the plugin enabled and ask the agent to list its
VeriPower skills to check that it loaded.

The flow's scripts require Python 3.10 or later and the packages in
[requirements.txt](../requirements.txt), installed in the Python environment
available to the agent. From a source checkout, install them with:

```bash
python3 -m pip install -r requirements.txt
```

The supplied tasks use Synopsys SpyGlass, VCS with UVM, Verdi waveform tools,
Design Compiler and PrimeTime for timing and power analysis. Prepare the tools,
licenses and cell libraries needed by your delivery and its prerequisites, with
their configuration available in the environment used to launch the agent harness. See
[EDA Tool Environment](eda-env.md) for the required settings and tool-specific
troubleshooting.

To check readiness, use a separate session and ask:

> Run the env-precheck skill for functional verification and synthesis, including their prerequisites.

The check probes tool availability and runs small license and execution checks.
It reports which tasks can run and what needs attention. Resolve missing
prerequisites before running the affected work. You can prepare requirements
while configuring the tools.

### Import memory (optional)

Use `memory-import` to tell the agent what to remember from your existing materials.
You can select entire documents or specific passages, or choose from the
[VeriPower team's recommended engineering practices](recommended-practices.md).

Agents working in your workspace can retrieve and use these memories when relevant
to a task. The current agent harness manages memory and determines its scope.

## 2. Define the task

Choose an engineering workspace and provide the original requirements and references.
You can ask the agent to organize them in the following layout, or prepare the files yourself:

```text
workspace_dir/
└── intent/
    ├── brainstorm.md
    └── ...                 Reference models, register maps or other reference materials
```

The input filename `intent/brainstorm.md` is fixed. You can place an existing
specification there using its own format. Include:

- Required behavior, interfaces, clocks and resets.
- Timing, area, power and coverage targets, with units and applicable conditions.
- The role of each reference, including any existing RTL or tests.
- Open design choices, decisions you delegate, and targets intentionally left unconstrained.

Copy the reference files into `intent/` and cite them from the requirements.
Files elsewhere are not automatically included as original input. A symbolic
link does not track changes to its target's contents, so copy authoritative
material rather than relying on a link to an external file.

If you need help establishing the requirements, use the `brainstorm` skill in a
separate session:

> Run the brainstorm skill for {workspace_dir}. Use the supplied requirements and references to establish the design task.

Review the resulting `intent/brainstorm.md` and its referenced material before
starting the flow. An existing suitable specification can be used directly;
`brainstorm` is one way to prepare it. Existing RTL and tests can be supplied as
references, but placing them in the workspace does not register completed tasks.

Choose what you want this task to deliver. You can describe the goal to the agent
or provide a declaration such as:

```yaml
workspace: ./projects/fifo
targets:
  - simulation
  - synthesis
```

`workspace` identifies the engineering directory. You can choose a new location
or use an existing project with its materials, results and history. Relative
paths are resolved from the declaration's directory. Changing this value selects
a different directory; moving a project requires moving its files.

`targets` names the task conclusions you need, not an execution sequence.
The [task table](#4-review-and-save-results) lists the available names and their
deliverables. The engine determines execution order and includes prerequisite
work and checks: synthesis, for example, requires lint/CDC as well as specification
and RTL. The original requirements govern the engineering work.

The declaration's filename is your choice. Ask the agent to use your file, or
let it create and submit one from your request. Goals are saved in the workspace;
edits to the declaration take effect when the agent submits it again. Keep the
current goals until the delivery is complete, then select the next delivery as
described in [continuing a project](#5-continue-or-revise-a-project).

State which engineering decisions you reserve and whether the task needs a
recorded acceptance. The agent proceeds within your authorization and asks for
information or decisions it needs from you. The harness controls tool execution
permissions.

## 3. Run and follow the work

Start a new session with VeriPower enabled and ask:

> Run the design-flow skill for {workspace_dir}, using the original requirements and references I provided. Complete functional verification and synthesis for this task.

If you prepared a declaration, include its path and ask the agent to use it.

To check progress, ask:

> Report the current status of {workspace_dir}, including unfinished work, failed checks and any decision needed from me.

When reviewing progress, distinguish your selected targets from the work needed
to establish them. The latter includes prerequisites and can also include repairs
or reassessment after artifact changes. The status view lists the eight
conclusion-producing tasks; diagnosis by `simulation-triage` is recorded in the run
history. A task marked `missing` outside the required work is not a delivery blocker.

The task labels mean:

| Status | Meaning and next step |
|---|---|
| `missing` | No result has been collected yet. The agent arranges the work if this task is required. |
| `in-flight` | Work has been dispatched and its result has not yet been collected. |
| `valid` | The latest result passes and still matches the recorded files. |
| `stale` | A recorded input or output changed after a pass; the affected work needs reassessment. |
| `failed` | The latest task assessment failed; the agent investigates the cause and arranges repair. |
| `blocked` | Collection could not obtain a usable task result; the agent must resolve the reported cause. |

If work stops, ask for the affected task, the relevant evidence and the proposed
next action. For missing tools or licenses, use the environment guide and
`env-precheck`. For a design or verification finding, provide any requested
requirements clarification and let the agent investigate and repair it.

## 4. Review and save results

You can review published results as work progresses. Ask for a summary tied to
the original requirements:

> Summarize the results for {workspace_dir} against the original requirements. Include the verdict and technical evidence for each requirement, measurement conditions, unresolved findings and any requirements that need assessment outside the flow.

Review the tasks involved in your delivery using the table below. Its task
identifiers are also the available values for `targets`. Directories are relative
to `{workspace_dir}`; filenames are relative to the directory in their row.
Each task's `result.json` records its verdict and the artifacts actually published.

| Task and review area | Directory | Files to start with |
|---|---|---|
| `specification` — Design description and requirements ledger | `Design/specification/` | `design.md`, `requirements.json` |
| `simulation-plan` — Verification planning | `Verification/simulation-plan/` | `verification-plan.md` |
| `rtl-design` — RTL implementation | `Design/rtl-design/` | `src/`, `rtl-files.json` |
| `simulation` — Functional simulation | `Verification/simulation/` | `case-results-summary.md`, `structural-coverage.json`, `check-review.md` |
| `lint-cdc` — Lint / CDC | `Design/lint-cdc/` | `lint-report.txt`, `cdc-report.txt` |
| `synthesis` — Logic synthesis | `Design/synthesis/` | `out/`, `reports/` |
| `timing-analysis` — Timing analysis | `Design/timing-analysis/` | `timing-report.txt` |
| `power-analysis` — Power analysis | `Verification/power-analysis/` | `analysis.md`, `reports_ptpx/` |

Use the requirement identifiers in the ledger to trace design decisions,
testpoints and task verdicts back to the original requirements. Check that
requirements have not been omitted or weakened. Then check the following:

- Compare the test plan with actual execution results and identify
  requirements that remain unchecked. Expected behavior should be derived from
  requirements and independent reference materials.
- Check units, conditions and analysis scope. Power results are
  averages over the measurement interval for the executed scenarios.
- Review the grounds for waivers, unresolved findings and
  requirements whose assessment is assigned outside the flow.

### Completion and acceptance

The delivery is complete when every required task has a passing result
applicable to the current artifacts and all dispatched runs have been collected.
Ask the agent to summarize which requirements have been assessed and which need
later work.

When the task calls for an acceptance record, ask the agent to review the
conclusions and corresponding deliverables, then record the authorized decision through
`signoff`. If you have reserved that decision, the agent presents the evidence
and waits for your confirmation. The acceptance record is tied to that evidence;
new task conclusions need a new acceptance when that is in scope.

### Save the project

Keep the requirements, design and verification sources, constraints and evidence
needed to review the delivery. The published RTL, UVM sources, constraints,
netlist and reports can be used outside VeriPower with their required files,
libraries and environment settings.

To preserve a project you can resume, wait for active work to end and save an
independent copy of the entire engineering workspace, including `events.jsonl`, the
published results and `runs/`. Retain the tool and library configuration too.
Published and run files can share content through hard links, so the archive
must be independent of the working copy.

## 5. Continue or revise a project

### Select the next delivery

Once the current delivery is complete, you can continue in the same workspace:

> Continue timing analysis in the same workspace.

The agent updates the declaration's `targets` and submits it again, reusing
applicable specification, RTL, lint/CDC and synthesis results.

### Change the design or verification

Describe the intended change and what must remain true. For example:

> Diagnose and resolve this timing issue in {workspace_dir}, then run the affected checks. Preserve the required functionality and interfaces.

If you made edits yourself, identify the files and keep the changes in version
control. Ask the flow to reassess them and state which edits must be preserved.
The agent analyzes the actual impact of the change to determine which evidence
can be reused and which checks must be repeated. Depending on the implementation,
analysis conditions and measurement scope, it may repeat tool runs or reassess
existing measurements to produce a new task conclusion.

### Change the requirements

First have the agent finish or stop active work and collect its results. The flow
keeps `intent/` read-only, so ask the agent to restore write access for the files
and directories being revised. Then update the original requirements in
`intent/brainstorm.md` and any affected references.

You can use `brainstorm` again in a separate session to resolve the change, with
the existing document as input. Review the revised requirements, then resume
`design-flow` so the agent can reassess the required work against the updated materials.

### Continue after an interruption

Keep the engineering workspace and open a new session with VeriPower enabled:

> Continue the design flow for {workspace_dir} with its saved goals. Report progress and resume the unfinished work.

The agent resumes from the saved goals, project history and current files,
reconciles outstanding work and reuses passing results whose recorded inputs and
outputs still match. Reopening a session does not require a new target selection.

For the method and coordination mechanisms behind these operations, see
[Architecture](ARCHITECTURE.md).
