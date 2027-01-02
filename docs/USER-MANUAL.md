# VeriPower User Guide

[中文版](USER-MANUAL.zh.md)

This guide is for engineers using a coding agent for chip front-end development.
It covers preparing a task, running the flow, reviewing results and continuing
after changes or interruptions. In the prompts below, replace `{workspace_dir}`
with the absolute path to your engineering workspace: the
directory containing its requirements, generated artifacts and run history.

## 1. Prepare the environment

Follow the installation guide for your agent harness.

[Claude Code][claude] · [OpenCode][opencode] · [DeepSeek Harness][dsh] · [Codex][codex]

Start a session with the plugin enabled and ask the agent to list its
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

### Prepare the workspace

Choose a workspace and put the requirements and supporting files in `intent/`.
You can prepare the files yourself or ask the agent to organize them.

```text
workspace_dir/
├── AGENTS.md            Project instructions (optional)
├── CODING_RULES.md      Coding rules (optional)
└── intent/
    ├── brainstorm.md    Original requirements
    └── ...              Reference models, register maps and other inputs
```

Write the requirements in `intent/brainstorm.md`. You can keep the format of an
existing specification. Cover the following points.

- Required behavior, interfaces, clocks and resets.
- Timing, area, power and coverage targets, with units and applicable conditions.
- The role of each reference, including any existing RTL or tests.
- Open design choices, decisions you delegate, and targets intentionally left unconstrained.

Cite each reference in the requirements and copy the file into `intent/`.
The flow tracks both a symbolic link's target path and the contents it reaches,
but backing up the link alone does not save an external file.

If the requirements are still taking shape, start a separate session and ask
the agent to help refine them.

> Run the brainstorm skill for {workspace_dir}. Use the supplied requirements and references to establish the design task.

Review `intent/brainstorm.md` and its references before starting the flow.
Supplying existing RTL or tests as references does not mark any task as complete.

### Configure project coding rules (optional)

Your agent harness reads project instructions from a file such as `AGENTS.md`
or `CLAUDE.md` at the workspace root. To apply your team's guide to RTL and
verification code, add this line and point the link to your guide.

```markdown
Read and follow the applicable sections of the [project coding rules](CODING_RULES.md) when writing or reviewing code.
```

To use the [lowRISC Verilog Coding Style Guide](https://github.com/lowRISC/style-guides/blob/9c15ff5dce23eef969e00ab3715153967419eadd/VerilogCodingStyle.md),
run the following command from the workspace root. It saves the guide as
`CODING_RULES.md`, matching the link above.

```bash
curl -fsSL https://raw.githubusercontent.com/lowRISC/style-guides/9c15ff5dce23eef969e00ab3715153967419eadd/VerilogCodingStyle.md \
  -o CODING_RULES.md
```

### Choose deliverables

Tell the agent what you want to accomplish or supply a declaration file.
This example requests functional verification and synthesis.

```yaml
workspace: ./projects/fifo
targets:
  - simulation
  - synthesis
```

`workspace` points to a new or existing project. Relative paths resolve from
the directory containing the declaration. If you move the project directory,
update `workspace` only if the old path no longer points to it.

Use `targets` to specify which tasks must have valid results for this delivery.
The [task table](#4-review-and-save-results) lists the available targets and
their deliverables. The engine schedules work in dependency order, reuses valid
results and runs any outstanding prerequisites. For example, synthesis requires
a specification, RTL and a passing lint/CDC result.

You can name the declaration file yourself or ask the agent to create one.
The workspace stores the goals when the agent submits the declaration. Edits
take effect on resubmission. Keep the goals fixed until the current delivery
is complete, then [select the next delivery](#5-continue-or-revise-a-project).

Tell the agent which decisions need your approval and whether to record formal
acceptance. The agent works within that authority and asks for input as needed.
The harness controls tool permissions.

## 3. Run and follow the work

Launch your agent harness from the workspace root to load the project instructions.
In a new session with VeriPower enabled, ask the agent to start the flow.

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
| `simulation-plan` — Verification planning | `Verification/simulation-plan/` | `plan/verification-plan.md` and supporting files under `plan/` |
| `rtl-design` — RTL implementation | `Design/rtl-design/` | `src/`, `rtl-files.json` |
| `simulation` — Functional simulation | `Verification/simulation/` | `case-results-summary.md`, `structural-coverage.json`, `check-review.md`, `logs/` |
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
libraries and environment settings. Include symbolic link targets in the same
task delivery, not just in the run directory.

Archive any builds you need before rerunning a task. Once all runs have been
collected and the task has a valid new pass, VeriPower may remove private,
unreferenced build outputs from its earlier deliveries: Lint/CDC
`spyglass_work/**/*.sdb`, simulation `simv`, `simv.daidir/` and `csrc/`, and
power analysis `work/`. Keep source files and evidence outside these paths.

To preserve a project you can resume, wait for active work to end and save an
independent copy of the entire engineering workspace, including `events.jsonl`, the
published results and `runs/`. Retain the tool and library configuration too.
Published and run files can share content through hard links, so the archive
must be independent of the working copy.

The verification plan now lives under `plan/`, and directory and symbolic link
fingerprints have changed. Keep the original runtime for reviewing older projects:
after an upgrade, earlier results may
appear stale and the original signoff may no longer apply.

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
[Architecture][architecture].

[claude]: ../.claude/README.md
[opencode]: ../.opencode/README.md
[dsh]: ../.dsh/README.md
[codex]: ../.codex-plugin/README.md
[architecture]: ARCHITECTURE.md
