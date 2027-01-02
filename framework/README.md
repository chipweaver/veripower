# VeriPower framework

This directory contains the shared runtime, result schemas and orchestration prompts.
This guide maps their responsibilities, consumers and source entry points.

## Components

| Path | Responsibility | Main consumers |
|---|---|---|
| [references/schemas/envelope.schema.json](references/schemas/envelope.schema.json) | Shared task-result envelope, composed into task schemas through `$ref`. | Task result schemas, `store.py` |
| [references/schemas/events/](references/schemas/events/) | Event schemas for the workspace's `events.jsonl`. | `store.py` |
| [references/prompts/task-subagent.md.tpl](references/prompts/task-subagent.md.tpl) | Background executor prompt template, rendered with the task and workdir. | `design-flow` |
| [scripts/kernel.py](scripts/kernel.py) | CLI commands, dispatch arguments, outcome derivation and workspace updates. | `design-flow`, manual callers |
| [scripts/rules.py](scripts/rules.py) | Task registry, artifact dependencies and engineering prerequisites. | `workflow.py`, `facts.py`, `schedule.py`, `store.py`, `kernel.py` |
| [scripts/configuration.py](scripts/configuration.py) | Declaration reading and workspace path resolution. | `kernel.py` |
| [scripts/workflow.py](scripts/workflow.py) | Target validation, saved selection, recorded work scope and dependency closure. | `configuration.py`, `facts.py`, `schedule.py`, `kernel.py` |
| [scripts/facts.py](scripts/facts.py) | Event queries, fingerprints, proof validity, input availability and signoff readiness. | `schedule.py`, `store.py`, `kernel.py` |
| [scripts/schedule.py](scripts/schedule.py) | Runnable candidates and next-action selection from required work and repair duties. | `kernel.py` |
| [scripts/store.py](scripts/store.py) | Event I/O, schema validation, input protection, workdir preparation, publication and retirement of superseded builds. | `kernel.py` |

## Source entry points

Start with `kernel.main` for CLI routing and `configuration.load` for declaration
reading. `rules.RULES` defines tasks; `workflow.selection` and `workflow.closure`
resolve the saved targets and their dependencies. `schedule.decide` selects the
next action, `facts.proof_valid` checks conclusion validity, and `store.promote`
publishes run outputs. Publication and carry rules do not authorize deletion:
`store.retire_builds` checks superseded tool outputs separately after collection.

Command syntax is available through `kernel.py <verb> --help`. Commands return
JSON; inspect the response as well as the exit status, because a refused operation
can return `ok: false` with exit status 0. Argument and execution errors can exit
nonzero.

## Task declarations and results

Task instructions, scripts and references live under [skills/](../skills/).
Each task is registered as a `Rule` in `rules.RULES`. Input selectors identify
artifact producers and upstream repair owners; `requires` declares prerequisite
conclusions. `FORWARD_PRIORITY` sets scheduling and collection priority.

`rules.proof_tasks()` lists tasks with a declared `proof`, used for delivery targets
and the status response's `tasks` mapping. `simulation-triage` records diagnoses.

Task CLIs write results using the shared envelope and their task's result schema.
[design-flow](../skills/design-flow/SKILL.md) coordinates execution and collection
through the kernel. Registered task names appear in the envelope's `task` enum;
tasks with a `proof` also appear in the specification's
[requirement schema](../skills/specification/references/requirements.schema.json) `judge` enum.
